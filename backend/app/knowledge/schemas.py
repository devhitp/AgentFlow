"""Pydantic schemas for knowledge bases, documents, chunks, search, and bindings."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.knowledge_document import IngestionStatus

MAX_KB_NAME_LENGTH = 120
MAX_KB_DESC_LENGTH = 2000


class KnowledgeBaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_KB_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_KB_DESC_LENGTH)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Knowledge base name cannot be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class KnowledgeBaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_KB_NAME_LENGTH)
    description: str | None = Field(default=None, max_length=MAX_KB_DESC_LENGTH)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Knowledge base name cannot be empty")
        return cleaned

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class KnowledgeBaseResponse(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    document_count: int = 0
    completed_documents: int = 0
    failed_documents: int = 0
    processing_documents: int = 0
    created_at: datetime
    updated_at: datetime


class KnowledgeBaseListResponse(BaseModel):
    items: list[KnowledgeBaseResponse]
    total: int
    limit: int
    offset: int


class DocumentResponse(BaseModel):
    id: UUID
    knowledge_base_id: UUID
    owner_id: UUID
    display_filename: str
    mime_type: str
    file_size_bytes: int
    checksum_sha256: str
    status: IngestionStatus
    metadata_json: dict[str, Any] | None = None
    chunk_count: int
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class KnowledgeSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float = Field(default=0.25, ge=0.0, le=1.0)

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Search query cannot be empty")
        return cleaned


class RetrievedChunkResponse(BaseModel):
    chunk_id: UUID
    document_id: UUID
    knowledge_base_id: UUID
    source_filename: str
    page_number: int | None = None
    chunk_index: int
    text: str
    similarity_score: float


class KnowledgeSearchResponse(BaseModel):
    knowledge_base_id: UUID
    embedding_model: str
    embedding_dimensions: int
    results: list[RetrievedChunkResponse]
    duration_ms: int


class AgentKnowledgeBindingItem(BaseModel):
    knowledge_base_id: UUID
    name: str
    description: str | None
    document_count: int = 0
    enabled: bool
    updated_at: datetime | None = None


class AgentKnowledgeBindingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_base_id: UUID
    enabled: bool


class AgentKnowledgeBindingsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bindings: list[AgentKnowledgeBindingUpdate] = Field(default_factory=list, max_length=100)


class AgentKnowledgeBindingsResponse(BaseModel):
    agent_id: UUID
    items: list[AgentKnowledgeBindingItem]


class EmbeddingStatusResponse(BaseModel):
    provider: str
    status: str
    model: str
    dimensions: int
    model_available: bool
    version: str | None = None


class EmbeddingModelsResponse(BaseModel):
    provider: str
    configured_model: str
    dimensions: int
    models: list[str]
