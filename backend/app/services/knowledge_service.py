"""Service layer for owner-scoped knowledge bases, documents, search, and agent bindings."""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.knowledge.ingestion import DocumentIngestionPipeline
from app.knowledge.retrieval import KnowledgeRetrievalService, SearchResultBundle
from app.knowledge.schemas import (
    AgentKnowledgeBindingItem,
    AgentKnowledgeBindingUpdate,
    KnowledgeBaseCreate,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdate,
)
from app.models.agent_knowledge_binding import AgentKnowledgeBinding
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_document import KnowledgeDocument
from app.services.agent import AgentService


def _kb_not_found() -> AppError:
    return AppError(
        "Knowledge base not found",
        code="knowledge_base_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _doc_not_found() -> AppError:
    return AppError(
        "Document not found",
        code="document_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class KnowledgeService:
    """Enforces ownership for knowledge bases, documents, search, and agent bindings."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        ingestion_pipeline: DocumentIngestionPipeline,
        retrieval_service: KnowledgeRetrievalService,
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._ingestion_pipeline = ingestion_pipeline
        self._retrieval_service = retrieval_service

    async def _get_owned_kb(self, *, owner_id: UUID, kb_id: UUID) -> KnowledgeBase:
        stmt = select(KnowledgeBase).where(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.owner_id == owner_id,
        )
        kb = (await self._session.execute(stmt)).scalar_one_or_none()
        if kb is None:
            raise _kb_not_found()
        return kb

    async def _build_kb_response(self, kb: KnowledgeBase) -> KnowledgeBaseResponse:
        stats_stmt = (
            select(KnowledgeDocument.status, func.count())
            .where(KnowledgeDocument.knowledge_base_id == kb.id)
            .group_by(KnowledgeDocument.status)
        )
        counts = {row[0]: int(row[1]) for row in (await self._session.execute(stats_stmt)).all()}
        return KnowledgeBaseResponse(
            id=kb.id,
            owner_id=kb.owner_id,
            name=kb.name,
            description=kb.description,
            document_count=sum(counts.values()),
            completed_documents=counts.get("completed", 0),
            failed_documents=counts.get("failed", 0),
            processing_documents=counts.get("processing", 0) + counts.get("pending", 0),
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )

    async def create_kb(
        self, *, owner_id: UUID, data: KnowledgeBaseCreate
    ) -> KnowledgeBaseResponse:
        kb = KnowledgeBase(owner_id=owner_id, name=data.name, description=data.description)
        self._session.add(kb)
        await self._session.commit()
        await self._session.refresh(kb)
        return await self._build_kb_response(kb)

    async def list_kbs(
        self, *, owner_id: UUID, limit: int, offset: int
    ) -> tuple[list[KnowledgeBaseResponse], int]:
        total = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(KnowledgeBase)
                    .where(KnowledgeBase.owner_id == owner_id)
                )
            ).scalar_one()
        )
        rows = (
            (
                await self._session.execute(
                    select(KnowledgeBase)
                    .where(KnowledgeBase.owner_id == owner_id)
                    .order_by(desc(KnowledgeBase.updated_at), desc(KnowledgeBase.id))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        items = [await self._build_kb_response(kb) for kb in rows]
        return items, total

    async def get_kb(self, *, owner_id: UUID, kb_id: UUID) -> KnowledgeBaseResponse:
        kb = await self._get_owned_kb(owner_id=owner_id, kb_id=kb_id)
        return await self._build_kb_response(kb)

    async def update_kb(
        self, *, owner_id: UUID, kb_id: UUID, data: KnowledgeBaseUpdate
    ) -> KnowledgeBaseResponse:
        kb = await self._get_owned_kb(owner_id=owner_id, kb_id=kb_id)
        updates = data.model_dump(exclude_unset=True)
        if "name" in updates:
            if updates["name"] is None:
                raise AppError("name cannot be null", code="invalid_kb_update", status_code=422)
            kb.name = updates["name"]
        if "description" in updates:
            kb.description = updates["description"]
        await self._session.commit()
        await self._session.refresh(kb)
        return await self._build_kb_response(kb)

    async def delete_kb(self, *, owner_id: UUID, kb_id: UUID) -> None:
        kb = await self._get_owned_kb(owner_id=owner_id, kb_id=kb_id)
        await self._session.delete(kb)
        await self._session.commit()

    async def upload_document(
        self,
        *,
        owner_id: UUID,
        kb_id: UUID,
        filename: str | None,
        content: bytes,
    ) -> KnowledgeDocument:
        await self._get_owned_kb(owner_id=owner_id, kb_id=kb_id)
        return await self._ingestion_pipeline.ingest(
            owner_id=owner_id,
            knowledge_base_id=kb_id,
            filename=filename,
            content=content,
        )

    async def list_documents(
        self,
        *,
        owner_id: UUID,
        kb_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[KnowledgeDocument], int]:
        await self._get_owned_kb(owner_id=owner_id, kb_id=kb_id)
        total = int(
            (
                await self._session.execute(
                    select(func.count())
                    .select_from(KnowledgeDocument)
                    .where(
                        KnowledgeDocument.owner_id == owner_id,
                        KnowledgeDocument.knowledge_base_id == kb_id,
                    )
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(KnowledgeDocument)
                    .where(
                        KnowledgeDocument.owner_id == owner_id,
                        KnowledgeDocument.knowledge_base_id == kb_id,
                    )
                    .order_by(desc(KnowledgeDocument.created_at), desc(KnowledgeDocument.id))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_document(self, *, owner_id: UUID, document_id: UUID) -> KnowledgeDocument:
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.owner_id == owner_id,
        )
        doc = (await self._session.execute(stmt)).scalar_one_or_none()
        if doc is None:
            raise _doc_not_found()
        return doc

    async def delete_document(self, *, owner_id: UUID, document_id: UUID) -> None:
        doc = await self.get_document(owner_id=owner_id, document_id=document_id)
        await self._session.delete(doc)
        await self._session.commit()

    async def search_kb(
        self,
        *,
        owner_id: UUID,
        kb_id: UUID,
        query: str,
        top_k: int,
        similarity_threshold: float,
        mode: str = "semantic",
        rerank: bool = False,
        document_ids: list[UUID] | None = None,
        filename_contains: str | None = None,
        page_number: int | None = None,
    ) -> SearchResultBundle:
        await self._get_owned_kb(owner_id=owner_id, kb_id=kb_id)
        return await self._retrieval_service.retrieve(
            owner_id=owner_id,
            knowledge_base_ids=[kb_id],
            query=query,
            top_k=top_k,
            similarity_threshold=similarity_threshold,
            mode=mode,  # type: ignore[arg-type]
            rerank=rerank,
            document_ids=document_ids,
            filename_contains=filename_contains,
            page_number=page_number,
        )

    async def get_enabled_kb_ids_for_agent(self, *, owner_id: UUID, agent_id: UUID) -> list[UUID]:
        stmt = (
            select(AgentKnowledgeBinding.knowledge_base_id)
            .join(KnowledgeBase, KnowledgeBase.id == AgentKnowledgeBinding.knowledge_base_id)
            .where(
                AgentKnowledgeBinding.agent_id == agent_id,
                AgentKnowledgeBinding.enabled.is_(True),
                KnowledgeBase.owner_id == owner_id,
            )
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_agent_knowledge_bindings(
        self, *, owner_id: UUID, agent_id: UUID
    ) -> list[AgentKnowledgeBindingItem]:
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)
        kbs = (
            (
                await self._session.execute(
                    select(KnowledgeBase)
                    .where(KnowledgeBase.owner_id == owner_id)
                    .order_by(desc(KnowledgeBase.updated_at))
                )
            )
            .scalars()
            .all()
        )
        bindings = {
            row.knowledge_base_id: row
            for row in (
                await self._session.execute(
                    select(AgentKnowledgeBinding).where(AgentKnowledgeBinding.agent_id == agent_id)
                )
            )
            .scalars()
            .all()
        }

        items: list[AgentKnowledgeBindingItem] = []
        for kb in kbs:
            doc_count = int(
                (
                    await self._session.execute(
                        select(func.count())
                        .select_from(KnowledgeDocument)
                        .where(KnowledgeDocument.knowledge_base_id == kb.id)
                    )
                ).scalar_one()
            )
            binding = bindings.get(kb.id)
            items.append(
                AgentKnowledgeBindingItem(
                    knowledge_base_id=kb.id,
                    name=kb.name,
                    description=kb.description,
                    document_count=doc_count,
                    enabled=binding.enabled if binding is not None else False,
                    updated_at=binding.updated_at if binding is not None else None,
                )
            )
        return items

    async def update_agent_knowledge_bindings(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        updates: list[AgentKnowledgeBindingUpdate],
    ) -> list[AgentKnowledgeBindingItem]:
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)

        kb_ids = [u.knowledge_base_id for u in updates]
        if len(kb_ids) != len(set(kb_ids)):
            raise AppError(
                "Duplicate knowledge base binding in request",
                code="duplicate_knowledge_binding",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        if kb_ids:
            owned_ids = set(
                (
                    await self._session.execute(
                        select(KnowledgeBase.id).where(
                            KnowledgeBase.owner_id == owner_id,
                            KnowledgeBase.id.in_(kb_ids),
                        )
                    )
                )
                .scalars()
                .all()
            )
            if owned_ids != set(kb_ids):
                raise AppError(
                    "One or more knowledge bases do not exist or are not owned by you.",
                    code="invalid_knowledge_base_binding",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

        existing = {
            row.knowledge_base_id: row
            for row in (
                await self._session.execute(
                    select(AgentKnowledgeBinding).where(AgentKnowledgeBinding.agent_id == agent_id)
                )
            )
            .scalars()
            .all()
        }

        for entry in updates:
            row = existing.get(entry.knowledge_base_id)
            if row is not None:
                row.enabled = entry.enabled
            else:
                self._session.add(
                    AgentKnowledgeBinding(
                        agent_id=agent_id,
                        knowledge_base_id=entry.knowledge_base_id,
                        enabled=entry.enabled,
                    )
                )
        await self._session.commit()
        return await self.list_agent_knowledge_bindings(owner_id=owner_id, agent_id=agent_id)
