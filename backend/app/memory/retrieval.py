"""Memory context formatting strictly separated from knowledge and system prompts."""

from __future__ import annotations

from app.models.agent_memory import AgentMemory
from app.security.prompt_injection import wrap_untrusted


def format_memory_context(
    memories: list[AgentMemory],
    *,
    max_bytes: int,
) -> tuple[str, list[AgentMemory]]:
    """Build a bounded memory context block from active agent-scoped memories."""
    if not memories:
        return "", []

    header = "### Persistent Agent Memory\nUser-approved notes scoped to this agent:\n"
    parts: list[str] = [header]
    used_bytes = len(header.encode("utf-8"))
    included: list[AgentMemory] = []

    for memory in memories:
        line = (
            wrap_untrusted(
                "MEMORY",
                memory.content,
                type=memory.memory_type,
            )
            + "\n"
        )
        line_bytes = len(line.encode("utf-8"))
        if used_bytes + line_bytes > max_bytes:
            break
        parts.append(line)
        used_bytes += line_bytes
        included.append(memory)

    if not included:
        return "", []
    return "".join(parts), included
