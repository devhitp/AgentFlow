"""Document ingestion pipeline: validate -> extract -> chunk -> batch embed -> persist."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.embeddings.base import EmbeddingError, EmbeddingProvider
from app.knowledge.chunking import ChunkingError, chunk_segments
from app.knowledge.extraction import DocumentExtractionError, extract_document
from app.models.document_chunk import DocumentChunk
from app.models.knowledge_document import KnowledgeDocument


@dataclass(frozen=True, slots=True)
class IngestionConfig:
    """Server-enforced limits for document ingestion."""

    max_file_bytes: int = 10 * 1024 * 1024
    max_extracted_chars: int = 500_000
    chunk_size_chars: int = 3200
    chunk_overlap_chars: int = 480
    max_chunks_per_document: int = 500
    embedding_batch_size: int = 16


class DocumentIngestionPipeline:
    """Executes deterministic document extraction, chunking, batch embedding, and cleanup."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        embedding_provider: EmbeddingProvider,
        config: IngestionConfig | None = None,
    ) -> None:
        self._session = session
        self._embedding_provider = embedding_provider
        self._config = config or IngestionConfig()

    async def _fail_and_cleanup(
        self,
        doc: KnowledgeDocument,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        # Capture PK before rollback so async SQLAlchemy does not expire and lazy-load doc.id.
        doc_id = doc.id
        await self._session.rollback()
        await self._session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == doc_id)
        )
        refreshed = await self._session.get(KnowledgeDocument, doc_id)
        if refreshed is not None:
            refreshed.status = "failed"
            refreshed.chunk_count = 0
            refreshed.error_code = error_code[:64]
            refreshed.error_message = error_message.strip()[:500]
            refreshed.completed_at = datetime.now(UTC)
            await self._session.commit()

    async def ingest(
        self,
        *,
        owner_id: UUID,
        knowledge_base_id: UUID,
        filename: str | None,
        content: bytes,
    ) -> KnowledgeDocument:
        """Validate, extract, chunk, embed in batches, and persist a document atomically."""
        try:
            extracted = extract_document(
                filename=filename,
                content=content,
                max_file_bytes=self._config.max_file_bytes,
                max_extracted_chars=self._config.max_extracted_chars,
            )
        except DocumentExtractionError as exc:
            raise AppError(
                exc.message,
                code=exc.code,
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

        # Duplicate checksum check scoped to this knowledge base.
        existing_stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.knowledge_base_id == knowledge_base_id,
            KnowledgeDocument.checksum_sha256 == extracted.checksum_sha256,
        )
        if (await self._session.execute(existing_stmt)).scalar_one_or_none() is not None:
            raise AppError(
                "This document already exists in the knowledge base (duplicate checksum).",
                code="duplicate_document",
                status_code=status.HTTP_409_CONFLICT,
            )

        doc = KnowledgeDocument(
            knowledge_base_id=knowledge_base_id,
            owner_id=owner_id,
            original_filename=extracted.display_filename,
            display_filename=extracted.display_filename,
            mime_type=extracted.mime_type,
            file_size_bytes=extracted.file_size_bytes,
            checksum_sha256=extracted.checksum_sha256,
            status="pending",
            metadata_json=extracted.metadata,
        )
        self._session.add(doc)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AppError(
                "This document already exists in the knowledge base (duplicate checksum).",
                code="duplicate_document",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        await self._session.refresh(doc)
        doc.status = "processing"
        await self._session.commit()

        try:
            chunks = chunk_segments(
                extracted.segments,
                chunk_size_chars=self._config.chunk_size_chars,
                chunk_overlap_chars=self._config.chunk_overlap_chars,
                max_chunks=self._config.max_chunks_per_document,
            )
            if not chunks:
                raise ChunkingError("No text chunks could be produced from the document.")

            info = self._embedding_provider.get_model_info()
            batch_size = self._config.embedding_batch_size
            all_vectors: list[tuple[float, ...]] = []
            resolved_model = info.model

            for start in range(0, len(chunks), batch_size):
                batch_texts = [c.content for c in chunks[start : start + batch_size]]
                embedded = await self._embedding_provider.embed_texts(batch_texts)
                if embedded.dimensions != info.dimensions:
                    raise EmbeddingError(
                        "Embedding model returned incompatible vector dimensions.",
                        code="embedding_dimension_mismatch",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                    )
                resolved_model = embedded.model
                all_vectors.extend(embedded.embeddings)

            for chunk, vector in zip(chunks, all_vectors, strict=True):
                meta = {"page_number": chunk.page_number} if chunk.page_number is not None else None
                self._session.add(
                    DocumentChunk(
                        document_id=doc.id,
                        knowledge_base_id=knowledge_base_id,
                        owner_id=owner_id,
                        chunk_index=chunk.chunk_index,
                        content=chunk.content,
                        metadata_json=meta,
                        embedding=list(vector),
                        embedding_model=resolved_model,
                        embedding_dimensions=info.dimensions,
                    )
                )

            doc.chunk_count = len(chunks)
            doc.embedding_model = resolved_model
            doc.embedding_dimensions = info.dimensions
            doc.status = "completed"
            doc.error_code = None
            doc.error_message = None
            doc.completed_at = datetime.now(UTC)
            await self._session.commit()
            await self._session.refresh(doc)
            return doc

        except ChunkingError as exc:
            await self._fail_and_cleanup(doc, error_code="chunking_error", error_message=str(exc))
            raise AppError(str(exc), code="chunking_error", status_code=400) from exc
        except EmbeddingError as exc:
            await self._fail_and_cleanup(doc, error_code=exc.code, error_message=exc.message)
            raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
        except Exception as exc:
            await self._fail_and_cleanup(
                doc,
                error_code="ingestion_error",
                error_message="An unexpected error occurred during document ingestion.",
            )
            raise AppError(
                "An unexpected error occurred during document ingestion.",
                code="ingestion_error",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc
