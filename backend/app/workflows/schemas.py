"""Strict Pydantic schemas for workflow definitions, runs, steps, and responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.workflow_execution import WorkflowExecutionStatus
from app.models.workflow_execution_approval import ApprovalStatus

WorkflowNodeType = Literal["start", "agent", "approval", "end"]
ConditionOperator = Literal["equals", "not_equals", "contains", "not_empty"]

MAX_WORKFLOW_NAME_LENGTH = 120
MAX_WORKFLOW_DESC_LENGTH = 2000
MAX_PROMPT_TEMPLATE_LENGTH = 8000
MAX_CONDITION_VALUE_LENGTH = 1000
MAX_RUN_INPUT_LENGTH = 16000
MAX_APPROVAL_INSTRUCTIONS_LENGTH = 4000
MAX_APPROVAL_TIMEOUT_SECONDS = 604800  # 7 days
MAX_DECISION_COMMENT_LENGTH = 2000


class EdgeCondition(BaseModel):
    """Safe declarative routing condition evaluated against explicit workflow state."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(
        min_length=1,
        max_length=128,
        description=(
            "Explicit state field: 'input.message', 'last_output', or 'steps.<key>.output'."
        ),
    )
    operator: ConditionOperator
    value: str | None = Field(default=None, max_length=MAX_CONDITION_VALUE_LENGTH)
    is_default: bool = False

    @field_validator("field")
    @classmethod
    def strip_field(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Condition field cannot be empty")
        return cleaned


class WorkflowNodeConfig(BaseModel):
    """Strict configuration allowed on agent and approval nodes."""

    model_config = ConfigDict(extra="forbid")

    # Agent node field
    prompt_template: str | None = Field(default=None, max_length=MAX_PROMPT_TEMPLATE_LENGTH)

    # Human approval node fields
    display_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    instructions: str | None = Field(default=None, max_length=MAX_APPROVAL_INSTRUCTIONS_LENGTH)
    context_template: str | None = Field(default=None, max_length=MAX_PROMPT_TEMPLATE_LENGTH)
    timeout_seconds: int | None = Field(default=None, ge=10, le=MAX_APPROVAL_TIMEOUT_SECONDS)


class WorkflowNodeCreate(BaseModel):
    """Node definition in workflow create/update requests."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    type: WorkflowNodeType
    agent_id: UUID | None = None
    config: WorkflowNodeConfig | None = None


class WorkflowEdgeCreate(BaseModel):
    """Directed edge definition in workflow create/update requests."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    target: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    condition: EdgeCondition | None = None
    is_default: bool = False
    priority: int = Field(default=0, ge=0, le=1000)


class WorkflowCreate(BaseModel):
    """Payload for creating a new multi-agent workflow DAG."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_WORKFLOW_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_WORKFLOW_DESC_LENGTH)
    is_active: bool = True
    nodes: list[WorkflowNodeCreate] = Field(min_length=2)
    edges: list[WorkflowEdgeCreate] = Field(min_length=1)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Workflow name cannot be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class WorkflowUpdate(BaseModel):
    """Partial update payload for a workflow definition."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_WORKFLOW_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_WORKFLOW_DESC_LENGTH)
    is_active: bool | None = None
    nodes: list[WorkflowNodeCreate] | None = None
    edges: list[WorkflowEdgeCreate] | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Workflow name cannot be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class WorkflowRunRequest(BaseModel):
    """Input payload for asynchronously executing a workflow."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=MAX_RUN_INPUT_LENGTH)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty")
        return cleaned

    @field_validator("idempotency_key")
    @classmethod
    def strip_idempotency_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ApprovalDecisionRequest(BaseModel):
    """Optional comment attached to a human approval or rejection decision."""

    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=MAX_DECISION_COMMENT_LENGTH)

    @field_validator("comment")
    @classmethod
    def strip_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ApprovalResponse(BaseModel):
    """Public representation of a persisted human-in-the-loop approval request."""

    id: UUID
    workflow_execution_id: UUID
    workflow_id: UUID
    workflow_name: str | None = None
    owner_id: UUID
    node_key: str
    display_name: str
    instructions: str
    context_json: dict[str, Any] | None = None
    status: ApprovalStatus
    decision: str | None = None
    decision_comment: str | None = None
    reviewer_id: UUID | None = None
    decided_at: datetime | None = None
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ApprovalListResponse(BaseModel):
    """Paginated list of human approval requests owned by the current user."""

    items: list[ApprovalResponse]
    total: int
    limit: int
    offset: int


class WorkflowNodeResponse(BaseModel):
    """Public representation of a persisted workflow node."""

    key: str
    type: WorkflowNodeType
    agent_id: UUID | None = None
    config: dict[str, Any] | None = None


class WorkflowEdgeResponse(BaseModel):
    """Public representation of a persisted workflow edge."""

    source: str
    target: str
    condition: dict[str, Any] | None = None
    is_default: bool = False
    priority: int = 0


class WorkflowResponse(BaseModel):
    """Full workflow definition response."""

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    is_active: bool
    nodes: list[WorkflowNodeResponse]
    edges: list[WorkflowEdgeResponse]
    agent_node_count: int
    created_at: datetime
    updated_at: datetime


class WorkflowListItemResponse(BaseModel):
    """Summary item for workflow listing pages."""

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    is_active: bool
    agent_node_count: int
    last_execution_status: WorkflowExecutionStatus | None = None
    created_at: datetime
    updated_at: datetime


class WorkflowListResponse(BaseModel):
    """Paginated list of workflows."""

    items: list[WorkflowListItemResponse]
    total: int
    limit: int
    offset: int


class WorkflowStepResponse(BaseModel):
    """Public representation of a persisted workflow step."""

    id: UUID
    workflow_execution_id: UUID
    node_key: str
    agent_id: UUID | None
    agent_name: str | None = None
    agent_execution_id: UUID | None
    sequence_number: int
    status: str
    input_json: dict[str, Any] | None
    output_json: dict[str, Any] | None
    duration_ms: int | None
    error_code: str | None
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None


class WorkflowExecutionResponse(BaseModel):
    """Public representation of a persisted workflow execution."""

    id: UUID
    workflow_id: UUID
    owner_id: UUID
    status: WorkflowExecutionStatus
    checkpoint_thread_id: str | None = None
    attempt_count: int = 0
    max_attempts: int = 3
    input_json: dict[str, Any]
    output_json: dict[str, Any] | None
    current_node_key: str | None
    total_nodes: int
    completed_nodes: int
    error_code: str | None
    error_message: str | None
    duration_ms: int | None
    cancel_requested_at: datetime | None = None
    paused_at: datetime | None = None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime | None = None
    pending_approval_id: UUID | None = None
    steps: list[WorkflowStepResponse] = Field(default_factory=list)
    approvals: list[ApprovalResponse] = Field(default_factory=list)


class WorkflowExecutionListResponse(BaseModel):
    """Paginated list of workflow executions."""

    items: list[WorkflowExecutionResponse]
    total: int
    limit: int
    offset: int
