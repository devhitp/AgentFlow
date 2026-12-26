"""Immutable configuration and data snapshot builder for reproducible evaluations.

Separates:
- ``config_snapshot``: target agent/workflow configuration, tool definitions/schemas/versions,
  evaluator suite configuration, execution limits, and KB/memory reference fingerprints.
- ``data_snapshot``: exact frozen ordered dataset test cases and expected outputs.
- ``snapshot_meta``: canonical SHA-256 hashes, honest reproducibility classification,
  mutable dependency list, and explicit replay limitations.

Guarantee boundary:
    Snapshots guarantee exact knowledge of the configuration and test inputs submitted
    at enqueue time. They do NOT guarantee bit-for-bit identical LLM outputs or immutable
    vector-store state when bound knowledge bases or agent memories are referenced by ID
    and content hash rather than full content/index copies.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from app.evaluations.schemas import (
    ReproducibilityLevel,
    SnapshotBundle,
    SnapshotMetadata,
    _deep_unfreeze_value,
)
from app.tools.schemas import ToolDefinition

SNAPSHOT_SCHEMA_VERSION = "1.0"
DEFAULT_TOOL_IMPL_VERSION = "builtin:v1"
_SHA256_HEX_PATTERN = re.compile(r"^[0-9a-f]{64}\Z")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _format_utc_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return aware.isoformat()
    return str(value)


def canonical_json_sha256(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest over strict RFC 8259 canonical JSON."""
    plain = _deep_unfreeze_value(payload)
    serialized = json.dumps(
        plain,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
        default=str,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def build_config_hash(config_snapshot: Mapping[str, Any]) -> str:
    """Return the canonical SHA-256 digest of a configuration snapshot."""
    return canonical_json_sha256(config_snapshot)


def _freeze(value: Any) -> Any:
    """Return an isolated deep copy so callers cannot mutate snapshots afterwards."""
    return copy.deepcopy(value)


def build_tool_snapshot(
    tool_definitions: Sequence[ToolDefinition],
    *,
    implementation_versions: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Freeze tool names, JSON schemas, limits, and implementation/version identifiers."""
    versions = implementation_versions or {}
    items: list[dict[str, Any]] = []
    for tool in sorted(tool_definitions, key=lambda t: t.name):
        schema_copy = _freeze(tool.input_schema)
        items.append(
            {
                "name": tool.name,
                "description": tool.description,
                "permission": tool.permission,
                "timeout_seconds": tool.timeout_seconds,
                "implementation_version": versions.get(tool.name, DEFAULT_TOOL_IMPL_VERSION),
                "schema_sha256": canonical_json_sha256(schema_copy),
                "input_schema": schema_copy,
            }
        )
    return items


def build_kb_reference_snapshots(
    kb_refs: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Record knowledge base IDs, document checksums, and embedding metadata.

    Marked explicitly as ``mutable_reference=True`` because documents can be added,
    deleted, or re-ingested after snapshot capture.
    """
    snapshots: list[dict[str, Any]] = []
    for ref in sorted(kb_refs, key=lambda r: str(r.get("kb_id", ""))):
        checksums = sorted(str(c) for c in ref.get("document_checksums", ()))
        if "document_count" in ref and ref["document_count"] is not None:
            doc_count = int(ref["document_count"])
            if doc_count != len(checksums):
                raise ValueError(
                    f"Knowledge base '{ref['kb_id']}' document_count ({doc_count}) "
                    f"does not match document_checksums length ({len(checksums)})"
                )
        else:
            doc_count = len(checksums)
        snapshots.append(
            {
                "kb_id": str(ref["kb_id"]),
                "name": str(ref.get("name", "")),
                "document_count": doc_count,
                "document_checksums": checksums,
                "embedding_model": ref.get("embedding_model"),
                "embedding_dimensions": ref.get("embedding_dimensions"),
                "mutable_reference": True,
            }
        )
    return snapshots


def build_memory_reference_snapshots(
    memory_refs: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Record persistent memory IDs, types, content hashes, and UTC updated_at markers."""
    snapshots: list[dict[str, Any]] = []
    for ref in sorted(memory_refs, key=lambda r: str(r.get("memory_id", ""))):
        raw_content = ref.get("content")
        if raw_content is not None:
            content_hash = canonical_json_sha256(str(raw_content))
        else:
            provided = ref.get("content_sha256")
            if not isinstance(provided, str) or not _SHA256_HEX_PATTERN.fullmatch(provided.lower()):
                raise ValueError(
                    f"Memory reference '{ref['memory_id']}' must provide either 'content' "
                    "or a valid 64-char hex 'content_sha256'"
                )
            content_hash = provided.lower()
        snapshots.append(
            {
                "memory_id": str(ref["memory_id"]),
                "memory_type": str(ref.get("memory_type", "")),
                "content_sha256": content_hash,
                "updated_at": _format_utc_iso(ref.get("updated_at")),
                "mutable_reference": True,
            }
        )
    return snapshots


def build_data_snapshot(
    *,
    dataset_id: str,
    dataset_name: str,
    dataset_version: int,
    target_type: str,
    cases: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build an exact frozen copy of dataset metadata and ordered benchmark cases."""
    frozen_cases: list[dict[str, Any]] = []
    ordered = sorted(
        cases,
        key=lambda c: (int(c.get("sequence_number", 0)), str(c.get("case_key", ""))),
    )
    for case in ordered:
        frozen_cases.append(
            {
                "case_id": str(case["case_id"]) if case.get("case_id") is not None else None,
                "case_key": str(case["case_key"]),
                "category": case.get("category"),
                "sequence_number": int(case.get("sequence_number", 1)),
                "input_message": str(case["input_message"]),
                "expected_output": case.get("expected_output"),
                "expected_tools": _freeze(case.get("expected_tools")),
                "expected_tool_args": _freeze(case.get("expected_tool_args")),
                "expected_workflow_status": case.get("expected_workflow_status"),
                "reference_context": case.get("reference_context"),
                "metadata_json": _freeze(case.get("metadata_json")),
            }
        )
    return {
        "dataset_id": str(dataset_id),
        "dataset_name": str(dataset_name),
        "dataset_version": int(dataset_version),
        "target_type": str(target_type),
        "case_count": len(frozen_cases),
        "cases": frozen_cases,
    }


def _finalize_bundle(
    *,
    config_snapshot: dict[str, Any],
    data_snapshot: dict[str, Any],
    mutable_dependencies: list[str],
    extra_limitations: list[str] | None = None,
    captured_at: datetime | None = None,
) -> SnapshotBundle:
    frozen_config = _freeze(config_snapshot)
    frozen_data = _freeze(data_snapshot)
    config_hash = canonical_json_sha256(frozen_config)
    data_hash = canonical_json_sha256(frozen_data)
    combined_hash = canonical_json_sha256({"config_hash": config_hash, "data_hash": data_hash})

    limitations: list[str] = [
        "LLM inference is non-deterministic even at low temperature; exact token-for-token "
        "replay is not guaranteed.",
    ]
    if mutable_dependencies:
        limitations.append(
            "One or more bound knowledge bases or persistent memories are stored as mutable "
            "references (IDs and checksums/hashes), not full vector-index snapshots."
        )
    if extra_limitations:
        limitations.extend(extra_limitations)

    level: ReproducibilityLevel = (
        "reference_backed_mutable" if mutable_dependencies else "config_and_data_frozen"
    )
    meta = SnapshotMetadata(
        schema_version=SNAPSHOT_SCHEMA_VERSION,
        config_hash=config_hash,
        data_hash=data_hash,
        combined_hash=combined_hash,
        reproducibility_level=level,
        mutable_dependencies=tuple(sorted(set(mutable_dependencies))),
        limitations=tuple(limitations),
        captured_at=captured_at or _utc_now(),
    )
    return SnapshotBundle(
        config_snapshot=frozen_config,
        data_snapshot=frozen_data,
        snapshot_meta=meta,
    )


def _build_suite_snapshot(suite: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "suite_id": str(suite["suite_id"]) if suite.get("suite_id") is not None else None,
        "name": str(suite.get("name", "")),
        "version": int(suite.get("version", 1)),
        "evaluators": _freeze(suite.get("evaluators", [])),
        "thresholds": _freeze(suite.get("thresholds")),
        "judge": {
            "provider": suite.get("judge_provider"),
            "model": suite.get("judge_model"),
            "temperature": suite.get("judge_temperature"),
            "max_tokens": suite.get("judge_max_tokens"),
        },
    }


def _freeze_agent_config(agent: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "agent_id": str(agent["agent_id"]),
        "name": str(agent.get("name", "")),
        "description": agent.get("description"),
        "system_prompt": str(agent["system_prompt"]),
        "provider": str(agent["provider"]),
        "model_name": str(agent["model_name"]),
        "temperature": float(agent["temperature"]),
        "max_tokens": int(agent["max_tokens"]),
        "is_active": bool(agent.get("is_active", True)),
        "updated_at": _format_utc_iso(agent.get("updated_at")),
    }


def build_agent_snapshot_bundle(
    *,
    agent: Mapping[str, Any],
    tools: Sequence[ToolDefinition],
    suite: Mapping[str, Any],
    data_snapshot: Mapping[str, Any],
    execution_limits: Mapping[str, Any],
    kb_refs: Sequence[Mapping[str, Any]] = (),
    memory_refs: Sequence[Mapping[str, Any]] = (),
    tool_implementation_versions: Mapping[str, str] | None = None,
    captured_at: datetime | None = None,
) -> SnapshotBundle:
    """Build separated config/data snapshots for an agent evaluation run."""
    kb_snaps = build_kb_reference_snapshots(kb_refs)
    memory_snaps = build_memory_reference_snapshots(memory_refs)

    mutable_deps: list[str] = []
    if kb_snaps:
        mutable_deps.append("knowledge_bases")
    if memory_snaps:
        mutable_deps.append("agent_memories")

    config_snapshot = {
        "target_type": "agent",
        "target": _freeze_agent_config(agent),
        "tools": build_tool_snapshot(tools, implementation_versions=tool_implementation_versions),
        "knowledge_bases": kb_snaps,
        "memories": memory_snaps,
        "suite": _build_suite_snapshot(suite),
        "execution_limits": _freeze(dict(execution_limits)),
    }
    return _finalize_bundle(
        config_snapshot=config_snapshot,
        data_snapshot=dict(data_snapshot),
        mutable_dependencies=mutable_deps,
        captured_at=captured_at,
    )


def build_workflow_snapshot_bundle(
    *,
    workflow: Mapping[str, Any],
    nodes: Sequence[Mapping[str, Any]],
    edges: Sequence[Mapping[str, Any]],
    agent_configs: Mapping[str, Mapping[str, Any]],
    agent_tools: Mapping[str, Sequence[ToolDefinition]],
    suite: Mapping[str, Any],
    data_snapshot: Mapping[str, Any],
    execution_limits: Mapping[str, Any],
    kb_refs_by_agent: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    memory_refs_by_agent: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    tool_implementation_versions: Mapping[str, str] | None = None,
    captured_at: datetime | None = None,
) -> SnapshotBundle:
    """Build separated config/data snapshots for a LangGraph workflow evaluation run."""
    kb_map = kb_refs_by_agent or {}
    mem_map = memory_refs_by_agent or {}

    frozen_nodes = sorted(
        (
            {
                "node_key": str(n["node_key"]),
                "node_type": str(n["node_type"]),
                "agent_id": str(n["agent_id"]) if n.get("agent_id") is not None else None,
                "config": _freeze(n.get("config")),
            }
            for n in nodes
        ),
        key=lambda item: item["node_key"],
    )
    frozen_edges = sorted(
        (
            {
                "source_node_key": str(e["source_node_key"]),
                "target_node_key": str(e["target_node_key"]),
                "condition": _freeze(e.get("condition")),
                "priority": int(e.get("priority", 0)),
            }
            for e in edges
        ),
        key=lambda item: (item["source_node_key"], item["priority"], item["target_node_key"]),
    )

    normalized_agent_configs = {str(aid): cfg for aid, cfg in agent_configs.items()}
    normalized_agent_tools = {str(aid): defs for aid, defs in agent_tools.items()}
    for node in frozen_nodes:
        if node["node_type"] == "agent":
            node_aid = node["agent_id"]
            if not node_aid or node_aid not in normalized_agent_configs:
                raise ValueError(
                    f"Workflow agent node '{node['node_key']}' references missing agent "
                    f"configuration '{node_aid}'"
                )

    mutable_deps: list[str] = []
    frozen_agents: dict[str, dict[str, Any]] = {}
    for aid in sorted(normalized_agent_configs.keys()):
        kb_snaps = build_kb_reference_snapshots(kb_map.get(aid, ()))
        mem_snaps = build_memory_reference_snapshots(mem_map.get(aid, ()))
        if kb_snaps:
            mutable_deps.append("knowledge_bases")
        if mem_snaps:
            mutable_deps.append("agent_memories")
        frozen_agents[aid] = {
            "agent": _freeze_agent_config(normalized_agent_configs[aid]),
            "tools": build_tool_snapshot(
                normalized_agent_tools.get(aid, ()),
                implementation_versions=tool_implementation_versions,
            ),
            "knowledge_bases": kb_snaps,
            "memories": mem_snaps,
        }

    extra_limitations: list[str] = []
    if any(n["node_type"] == "approval" for n in frozen_nodes):
        extra_limitations.append(
            "Workflow includes one or more approval nodes; batch evaluation records "
            "approval interrupts as 'interrupted_approval' instead of blocking or auto-approving."
        )

    config_snapshot = {
        "target_type": "workflow",
        "target": {
            "workflow_id": str(workflow["workflow_id"]),
            "name": str(workflow.get("name", "")),
            "description": workflow.get("description"),
            "is_active": bool(workflow.get("is_active", True)),
            "updated_at": _format_utc_iso(workflow.get("updated_at")),
            "nodes": frozen_nodes,
            "edges": frozen_edges,
        },
        "agents": frozen_agents,
        "suite": _build_suite_snapshot(suite),
        "execution_limits": _freeze(dict(execution_limits)),
    }
    return _finalize_bundle(
        config_snapshot=config_snapshot,
        data_snapshot=dict(data_snapshot),
        mutable_dependencies=mutable_deps,
        extra_limitations=extra_limitations,
        captured_at=captured_at,
    )
