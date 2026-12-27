# AgentFlow — RAG Pipeline

## Overview

AgentFlow implements a retrieval-augmented generation pipeline for knowledge-grounded agent responses. The pipeline supports document ingestion, chunking, embedding, vector storage, hybrid retrieval, reranking, and context construction.

## RAG Pipeline Diagram

```mermaid
graph LR
    subgraph "Ingestion"
        Doc[Document Upload<br/>PDF, TXT, MD, CSV, JSON, HTML]
        Parse[Safe Parser<br/>pypdf, text extraction]
        Chunk[Chunking<br/>Configurable size/overlap]
        Embed[Embedding<br/>Ollama nomic-embed-text]
        Store[pgvector Storage<br/>PostgreSQL]
    end

    subgraph "Retrieval"
        Query[User Query]
        QEmbed[Query Embedding<br/>nomic-embed-text]
        SemSearch[Semantic Search<br/>pgvector cosine similarity]
        LexSearch[Lexical Search<br/>Dialect-safe keyword]
        RRF[RRF Fusion<br/>Reciprocal Rank Fusion]
        Rerank[Optional Reranking<br/>Local reranker]
    end

    subgraph "Generation"
        Context[Context Construction<br/>UNTRUSTED REFERENCE DATA delimiters]
        LLM[LLM Inference<br/>phi3:mini]
        Response[Agent Response]
    end

    Doc --> Parse --> Chunk --> Embed --> Store
    Query --> QEmbed --> SemSearch
    Query --> LexSearch
    SemSearch --> RRF
    LexSearch --> RRF
    RRF --> Rerank --> Context
    Context --> LLM --> Response
    Store -.-> SemSearch
```

## Pipeline Stages

### 1. Document Ingestion
- Supported formats: PDF, TXT, Markdown, CSV, JSON, HTML
- Safe parsing with pypdf for PDFs
- File size and type validation
- Owner-scoped document storage

### 2. Chunking
- Configurable chunk size and overlap
- Text splitting with boundary awareness
- Chunk metadata preserved (source, position)

### 3. Embedding
- Ollama `nomic-embed-text` model
- Batch embedding for efficiency
- Embeddings stored as pgvector columns

### 4. Vector Storage
- PostgreSQL with pgvector extension
- Cosine similarity search
- Owner-scoped retrieval (tenant isolation)

### 5. Hybrid Retrieval
- **Semantic**: pgvector cosine similarity search
- **Lexical**: Dialect-safe keyword search (SQLAlchemy)
- **Fusion**: Reciprocal Rank Fusion (RRF) combines both result sets
- Configurable weights and top-k

### 6. Reranking (Optional)
- Local reranker model for result refinement
- Applied after RRF fusion
- Configurable enable/disable

### 7. Context Construction
- Retrieved chunks wrapped in `UNTRUSTED REFERENCE DATA` delimiters
- XML breakout escaping applied
- Token budget management
- Source attribution preserved

### 8. Response Generation
- Context injected into agent system prompt
- LLM generates grounded response
- Lexical grounding evaluation available (P@K, R@K, MRR)

## Evaluation

AgentFlow includes deterministic RAG evaluation:
- **P@K**: Precision at K
- **R@K**: Recall at K
- **MRR**: Mean Reciprocal Rank
- **Lexical grounding**: Token overlap between response and source

## Security Boundaries

- Retrieved content marked as untrusted reference data
- XML breakout escaping prevents injection via document content
- Owner-scoped retrieval ensures tenant isolation
- No eval/exec in retrieval or ranking logic
```