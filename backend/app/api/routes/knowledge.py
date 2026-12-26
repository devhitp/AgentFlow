"""Knowledge base, document ingestion, semantic search, bindings, and embedding routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.api.deps import (
    AppSettingsDep,
    CurrentUser,
    EmbeddingProviderDep,
    KnowledgeServiceDep,
)
from app.core.errors import AppError
from app.embeddings.base import EmbeddingError
from app.knowledge.rag_eval import compute_rag_metrics
from app.knowledge.schemas import (
    AgentKnowledgeBindingsResponse,
    AgentKnowledgeBindingsUpdateRequest,
    DocumentListResponse,
    DocumentResponse,
    EmbeddingModelsResponse,
    EmbeddingStatusResponse,
    KnowledgeBaseCreate,
    KnowledgeBaseListResponse,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdate,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    RagEvaluateRequest,
    RagEvaluateResponse,
    RetrievedChunkResponse,
)
from app.models.knowledge_document import KnowledgeDocument

router = APIRouter(tags=["knowledge"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


def _serialize_doc(doc: KnowledgeDocument) -> DocumentResponse:
    return DocumentResponse(
        id=doc.id,
        knowledge_base_id=doc.knowledge_base_id,
        owner_id=doc.owner_id,
        display_filename=doc.display_filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        checksum_sha256=doc.checksum_sha256,
        status=doc.status,  # type: ignore[arg-type]
        metadata_json=doc.metadata_json,
        chunk_count=doc.chunk_count,
        embedding_model=doc.embedding_model,
        embedding_dimensions=doc.embedding_dimensions,
        error_code=doc.error_code,
        error_message=doc.error_message,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        completed_at=doc.completed_at,
    )


@router.get(
    "/providers/embeddings/status",
    response_model=EmbeddingStatusResponse,
    summary="Check embedding provider connectivity and configured model availability",
)
async def get_embedding_status(
    _current_user: CurrentUser,
    embedding_provider: EmbeddingProviderDep,
) -> EmbeddingStatusResponse:
    health = await embedding_provider.check_health()
    return EmbeddingStatusResponse(
        provider=health.provider,
        status=health.status,
        model=health.model,
        dimensions=health.dimensions,
        model_available=health.model_available,
        version=health.version,
    )


@router.get(
    "/providers/embeddings/models",
    response_model=EmbeddingModelsResponse,
    summary="List installed models on the embedding provider",
)
async def list_embedding_models(
    _current_user: CurrentUser,
    embedding_provider: EmbeddingProviderDep,
) -> EmbeddingModelsResponse:
    info = embedding_provider.get_model_info()
    try:
        models = await embedding_provider.list_models()
    except EmbeddingError as exc:
        raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
    return EmbeddingModelsResponse(
        provider=info.provider,
        configured_model=info.model,
        dimensions=info.dimensions,
        models=models,
    )


@router.post(
    "/knowledge-bases",
    response_model=KnowledgeBaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new knowledge base",
)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> KnowledgeBaseResponse:
    return await knowledge_service.create_kb(owner_id=current_user.id, data=payload)


@router.get(
    "/knowledge-bases",
    response_model=KnowledgeBaseListResponse,
    summary="List owned knowledge bases",
)
async def list_knowledge_bases(
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> KnowledgeBaseListResponse:
    items, total = await knowledge_service.list_kbs(
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return KnowledgeBaseListResponse(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/knowledge-bases/{knowledge_base_id}",
    response_model=KnowledgeBaseResponse,
    summary="Retrieve an owned knowledge base",
)
async def get_knowledge_base(
    knowledge_base_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> KnowledgeBaseResponse:
    return await knowledge_service.get_kb(owner_id=current_user.id, kb_id=knowledge_base_id)


@router.patch(
    "/knowledge-bases/{knowledge_base_id}",
    response_model=KnowledgeBaseResponse,
    summary="Update an owned knowledge base",
)
async def update_knowledge_base(
    knowledge_base_id: UUID,
    payload: KnowledgeBaseUpdate,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> KnowledgeBaseResponse:
    return await knowledge_service.update_kb(
        owner_id=current_user.id,
        kb_id=knowledge_base_id,
        data=payload,
    )


@router.delete(
    "/knowledge-bases/{knowledge_base_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned knowledge base",
)
async def delete_knowledge_base(
    knowledge_base_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> Response:
    await knowledge_service.delete_kb(owner_id=current_user.id, kb_id=knowledge_base_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a PDF, TXT, or Markdown document",
)
async def upload_document(
    knowledge_base_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
    settings: AppSettingsDep,
    file: UploadFile = File(...),  # noqa: B008
) -> DocumentResponse:
    max_bytes = settings.knowledge_max_file_bytes
    # Read bounded bytes (+1 to detect oversize uploads without buffering huge files).
    content = await file.read(max_bytes + 1)
    doc = await knowledge_service.upload_document(
        owner_id=current_user.id,
        kb_id=knowledge_base_id,
        filename=file.filename,
        content=content,
    )
    return _serialize_doc(doc)


@router.get(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=DocumentListResponse,
    summary="List documents in an owned knowledge base",
)
async def list_documents(
    knowledge_base_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> DocumentListResponse:
    rows, total = await knowledge_service.list_documents(
        owner_id=current_user.id,
        kb_id=knowledge_base_id,
        limit=limit,
        offset=offset,
    )
    return DocumentListResponse(
        items=[_serialize_doc(d) for d in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Retrieve an owned document's metadata and ingestion status",
)
async def get_document(
    document_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> DocumentResponse:
    doc = await knowledge_service.get_document(owner_id=current_user.id, document_id=document_id)
    return _serialize_doc(doc)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned document and its chunks",
)
async def delete_document(
    document_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> Response:
    await knowledge_service.delete_document(owner_id=current_user.id, document_id=document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/knowledge-bases/{knowledge_base_id}/search",
    response_model=KnowledgeSearchResponse,
    summary="Perform semantic vector search over an owned knowledge base",
)
async def search_knowledge_base(
    knowledge_base_id: UUID,
    payload: KnowledgeSearchRequest,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> KnowledgeSearchResponse:
    bundle = await knowledge_service.search_kb(
        owner_id=current_user.id,
        kb_id=knowledge_base_id,
        query=payload.query,
        top_k=payload.top_k,
        similarity_threshold=payload.similarity_threshold,
        mode=payload.mode,
        rerank=payload.rerank,
        document_ids=payload.document_ids,
        filename_contains=payload.filename_contains,
        page_number=payload.page_number,
    )
    return KnowledgeSearchResponse(
        knowledge_base_id=knowledge_base_id,
        embedding_model=bundle.embedding_model,
        embedding_dimensions=bundle.embedding_dimensions,
        duration_ms=bundle.duration_ms,
        mode_requested=bundle.mode_requested,
        mode_used=bundle.mode_used,
        reranked=bundle.reranked,
        insufficient_evidence=bundle.insufficient_evidence,
        diagnostics=bundle.diagnostics,
        results=[
            RetrievedChunkResponse(
                chunk_id=r.chunk_id,
                document_id=r.document_id,
                knowledge_base_id=r.knowledge_base_id,
                source_filename=r.source_filename,
                page_number=r.page_number,
                chunk_index=r.chunk_index,
                text=r.text,
                similarity_score=r.similarity_score,
            )
            for r in bundle.results
        ],
    )


@router.post(
    "/knowledge-bases/{knowledge_base_id}/evaluate",
    response_model=RagEvaluateResponse,
    summary="Evaluate retrieval quality and lexical grounding against ground truth",
)
async def evaluate_knowledge_base(
    knowledge_base_id: UUID,
    payload: RagEvaluateRequest,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> RagEvaluateResponse:
    bundle = await knowledge_service.search_kb(
        owner_id=current_user.id,
        kb_id=knowledge_base_id,
        query=payload.query,
        top_k=payload.top_k,
        similarity_threshold=payload.similarity_threshold,
        mode=payload.mode,
        rerank=payload.rerank,
        document_ids=payload.document_ids,
        filename_contains=payload.filename_contains,
        page_number=payload.page_number,
    )
    metrics = compute_rag_metrics(
        retrieved=bundle.results,
        relevant_chunk_ids=payload.relevant_chunk_ids,
        relevant_document_ids=payload.relevant_document_ids,
        expected_answer=payload.expected_answer,
        generated_answer=payload.generated_answer,
    )
    return RagEvaluateResponse(
        knowledge_base_id=knowledge_base_id,
        mode_requested=bundle.mode_requested,
        mode_used=bundle.mode_used,
        reranked=bundle.reranked,
        insufficient_evidence=bundle.insufficient_evidence,
        metrics=metrics,
        duration_ms=bundle.duration_ms,
        results=[
            RetrievedChunkResponse(
                chunk_id=r.chunk_id,
                document_id=r.document_id,
                knowledge_base_id=r.knowledge_base_id,
                source_filename=r.source_filename,
                page_number=r.page_number,
                chunk_index=r.chunk_index,
                text=r.text,
                similarity_score=r.similarity_score,
            )
            for r in bundle.results
        ],
    )


@router.get(
    "/agents/{agent_id}/knowledge",
    response_model=AgentKnowledgeBindingsResponse,
    summary="List available knowledge bases and binding states for an owned agent",
)
async def get_agent_knowledge(
    agent_id: UUID,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> AgentKnowledgeBindingsResponse:
    items = await knowledge_service.list_agent_knowledge_bindings(
        owner_id=current_user.id,
        agent_id=agent_id,
    )
    return AgentKnowledgeBindingsResponse(agent_id=agent_id, items=items)


@router.put(
    "/agents/{agent_id}/knowledge",
    response_model=AgentKnowledgeBindingsResponse,
    summary="Update knowledge base bindings for an owned agent",
)
async def update_agent_knowledge(
    agent_id: UUID,
    payload: AgentKnowledgeBindingsUpdateRequest,
    current_user: CurrentUser,
    knowledge_service: KnowledgeServiceDep,
) -> AgentKnowledgeBindingsResponse:
    items = await knowledge_service.update_agent_knowledge_bindings(
        owner_id=current_user.id,
        agent_id=agent_id,
        updates=payload.bindings,
    )
    return AgentKnowledgeBindingsResponse(agent_id=agent_id, items=items)
