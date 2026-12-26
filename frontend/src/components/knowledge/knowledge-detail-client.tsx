"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiClientError, knowledgeApi } from "@/lib/api-client";
import type {
  EmbeddingStatus,
  IngestionStatus,
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeSearchResponse,
} from "@/types/knowledge";

interface KnowledgeDetailClientProps {
  knowledgeBaseId: string;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function DocumentStatusBadge({ status }: { status: IngestionStatus }) {
  if (status === "completed") {
    return (
      <Badge variant="accent" className="text-[10px]">
        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
        Completed
      </Badge>
    );
  }
  if (status === "failed") {
    return (
      <Badge
        variant="outline"
        className="border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
      >
        <AlertCircle className="h-3 w-3" aria-hidden="true" />
        Failed
      </Badge>
    );
  }
  if (status === "processing") {
    return (
      <Badge variant="neutral" className="text-[10px]">
        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
        Processing
      </Badge>
    );
  }
  return (
    <Badge variant="outline" className="text-[10px]">
      <Clock className="h-3 w-3" aria-hidden="true" />
      Pending
    </Badge>
  );
}

export function KnowledgeDetailClient({ knowledgeBaseId }: KnowledgeDetailClientProps) {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [kb, setKb] = useState<KnowledgeBase | null>(null);
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [embeddingStatus, setEmbeddingStatus] = useState<EmbeddingStatus | null>(null);

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [deletingDocId, setDeletingDocId] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [topK, setTopK] = useState("5");
  const [searchMode, setSearchMode] = useState<"semantic" | "keyword" | "hybrid">("hybrid");
  const [rerank, setRerank] = useState(true);
  const [filenameFilter, setFilenameFilter] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchResult, setSearchResult] = useState<KnowledgeSearchResponse | null>(null);

  const refreshDocuments = useCallback(async () => {
    try {
      const [baseRes, docsRes] = await Promise.all([
        knowledgeApi.getBase(knowledgeBaseId),
        knowledgeApi.listDocuments(knowledgeBaseId, { limit: 100, offset: 0 }),
      ]);
      setKb(baseRes);
      setDocuments(docsRes.items);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setLoadError(
        error instanceof ApiClientError ? error.message : "Failed to refresh documents."
      );
    }
  }, [knowledgeBaseId, router]);

  useEffect(() => {
    let active = true;
    Promise.all([
      knowledgeApi.getBase(knowledgeBaseId),
      knowledgeApi.listDocuments(knowledgeBaseId, { limit: 100, offset: 0 }),
    ])
      .then(([baseRes, docsRes]) => {
        if (!active) return;
        setKb(baseRes);
        setDocuments(docsRes.items);
        setLoadError(null);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setLoadError(
          error instanceof ApiClientError ? error.message : "Knowledge base not found."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    knowledgeApi
      .embeddingStatus()
      .then((status) => {
        if (active) setEmbeddingStatus(status);
      })
      .catch(() => {
        if (active) setEmbeddingStatus(null);
      });

    return () => {
      active = false;
    };
  }, [knowledgeBaseId, router]);

  async function handleFileChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setUploadError(null);
    setUploadNotice(null);
    try {
      const doc = await knowledgeApi.uploadDocument(knowledgeBaseId, file);
      if (doc.status === "failed") {
        setUploadError(
          doc.error_message ??
            `Document "${doc.display_filename}" failed ingestion (${doc.error_code ?? "error"}).`
        );
      } else {
        setUploadNotice(
          `Ingested "${doc.display_filename}" (${doc.chunk_count} chunks indexed).`
        );
      }
      await refreshDocuments();
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setUploadError(
        error instanceof ApiClientError ? error.message : "Document upload failed."
      );
      await refreshDocuments();
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function handleDeleteDoc(doc: KnowledgeDocument) {
    if (!window.confirm(`Delete "${doc.display_filename}" and all its indexed chunks?`)) {
      return;
    }
    setDeletingDocId(doc.id);
    setUploadError(null);
    try {
      await knowledgeApi.deleteDocument(doc.id);
      await refreshDocuments();
    } catch (error) {
      setUploadError(
        error instanceof ApiClientError ? error.message : "Failed to delete document."
      );
    } finally {
      setDeletingDocId(null);
    }
  }

  async function handleSearch(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = searchQuery.trim();
    if (!trimmed) {
      setSearchError("Enter a search query.");
      return;
    }
    const parsedTopK = Number.parseInt(topK, 10);
    setSearching(true);
    setSearchError(null);
    try {
      const result = await knowledgeApi.search(knowledgeBaseId, {
        query: trimmed,
        top_k: Number.isFinite(parsedTopK) && parsedTopK > 0 ? Math.min(parsedTopK, 20) : 5,
        mode: searchMode,
        rerank,
        ...(filenameFilter.trim() ? { filename_contains: filenameFilter.trim() } : {}),
      });
      setSearchResult(result);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setSearchResult(null);
      setSearchError(
        error instanceof ApiClientError ? error.message : "Semantic search failed."
      );
    } finally {
      setSearching(false);
    }
  }

  if (loading) {
    return (
      <Card>
        <CardHeader className="space-y-2">
          <div className="h-5 w-48 animate-pulse rounded bg-muted" />
          <div className="h-3 w-72 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="h-40 w-full animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (loadError || !kb) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Knowledge base unavailable</CardTitle>
          <CardDescription>{loadError ?? "This knowledge base could not be found."}</CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild variant="outline" size="sm">
            <Link href="/knowledge">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Knowledge Bases
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-2 text-muted-foreground">
            <Link href="/knowledge">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Knowledge Bases
            </Link>
          </Button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
              {kb.name}
            </h1>
            <Badge variant="neutral" className="font-mono text-[10px]">
              {kb.document_count} {kb.document_count === 1 ? "doc" : "docs"}
            </Badge>
          </div>
          {kb.description ? (
            <p className="mt-1 text-sm text-muted-foreground">{kb.description}</p>
          ) : null}
          <p className="mt-1 font-mono text-[11px] text-muted-foreground">id: {kb.id}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void refreshDocuments()}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.txt,.md,.markdown"
            onChange={handleFileChange}
            className="sr-only"
            id="kb-upload-input"
            disabled={uploading}
          />
          <Button
            type="button"
            size="sm"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploading ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                Ingesting…
              </>
            ) : (
              <>
                <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                Upload Document
              </>
            )}
          </Button>
        </div>
      </div>

      {embeddingStatus && (!embeddingStatus.model_available || embeddingStatus.status !== "connected") ? (
        <div
          role="status"
          className="rounded-md border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-800 dark:text-amber-200"
        >
          {embeddingStatus.status !== "connected"
            ? "Embedding provider is disconnected. Document uploads will record as failed until embeddings are reachable."
            : `Configured embedding model "${embeddingStatus.model}" is not installed in Ollama. Uploads will fail cleanly without affecting other features.`}
        </div>
      ) : null}

      {uploadError ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {uploadError}
        </div>
      ) : null}

      {uploadNotice ? (
        <div
          role="status"
          className="rounded-md border border-accent-brand/25 bg-accent-brand/10 px-3.5 py-2.5 text-xs text-accent-brand"
        >
          {uploadNotice}
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm">
            <FileText className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Documents
          </CardTitle>
          <CardDescription>
            Supported formats: PDF (text-based, no OCR), TXT, and Markdown. Duplicate files are
            detected per knowledge base by SHA-256 checksum.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {documents.length === 0 ? (
            <div className="rounded-md border border-dashed border-border bg-muted/20 px-6 py-10 text-center">
              <p className="text-sm font-medium text-foreground">No documents uploaded</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Upload a PDF, TXT, or Markdown file to extract, chunk, and embed its contents.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-md border border-border">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <th className="px-3.5 py-2.5 font-medium">File</th>
                    <th className="px-3.5 py-2.5 font-medium">Status</th>
                    <th className="px-3.5 py-2.5 font-medium">Size</th>
                    <th className="px-3.5 py-2.5 font-medium">Chunks</th>
                    <th className="px-3.5 py-2.5 font-medium">Embedding</th>
                    <th className="px-3.5 py-2.5 font-medium">Uploaded</th>
                    <th className="px-3.5 py-2.5 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {documents.map((doc) => (
                    <tr key={doc.id} className="align-top">
                      <td className="px-3.5 py-3">
                        <p className="font-medium text-foreground">{doc.display_filename}</p>
                        {doc.status === "failed" && (doc.error_message || doc.error_code) ? (
                          <p className="mt-1 text-[11px] text-red-600 dark:text-red-400">
                            {doc.error_code ? `${doc.error_code}: ` : ""}
                            {doc.error_message ?? "Ingestion failed"}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-3.5 py-3">
                        <DocumentStatusBadge status={doc.status} />
                      </td>
                      <td className="px-3.5 py-3 font-mono text-[11px] text-muted-foreground">
                        {formatBytes(doc.file_size_bytes)}
                      </td>
                      <td className="px-3.5 py-3 font-mono text-[11px] text-muted-foreground">
                        {doc.chunk_count}
                      </td>
                      <td className="px-3.5 py-3 font-mono text-[11px] text-muted-foreground">
                        {doc.embedding_model
                          ? `${doc.embedding_model}${doc.embedding_dimensions ? ` (${doc.embedding_dimensions}d)` : ""}`
                          : "—"}
                      </td>
                      <td className="px-3.5 py-3 text-[11px] text-muted-foreground">
                        {formatDateTime(doc.created_at)}
                      </td>
                      <td className="px-3.5 py-3 text-right">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="h-7 w-7 p-0 text-muted-foreground hover:text-red-600 dark:hover:text-red-400"
                          disabled={deletingDocId === doc.id}
                          onClick={() => void handleDeleteDoc(doc)}
                          aria-label={`Delete ${doc.display_filename}`}
                        >
                          {deletingDocId === doc.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                          ) : (
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm">
            <Search className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Retrieval Diagnostics &amp; Search
          </CardTitle>
          <CardDescription>
            Test semantic (pgvector), lexical keyword, or RRF hybrid retrieval with optional local
            reranking and filename filtering.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={handleSearch} className="space-y-3">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
              <div className="flex-1 space-y-1.5">
                <Label htmlFor="kb-search-query">Query</Label>
                <Input
                  id="kb-search-query"
                  placeholder="Ask a question to preview retrieved document chunks…"
                  value={searchQuery}
                  onChange={(event) => setSearchQuery(event.target.value)}
                  disabled={searching}
                />
              </div>
              <div className="w-32 space-y-1.5">
                <Label htmlFor="kb-search-mode">Mode</Label>
                <select
                  id="kb-search-mode"
                  value={searchMode}
                  onChange={(event) =>
                    setSearchMode(event.target.value as "semantic" | "keyword" | "hybrid")
                  }
                  disabled={searching}
                  className="flex h-9 w-full rounded-md border border-input bg-background px-2 text-xs"
                >
                  <option value="hybrid">Hybrid (RRF)</option>
                  <option value="semantic">Semantic</option>
                  <option value="keyword">Keyword</option>
                </select>
              </div>
              <div className="w-24 space-y-1.5">
                <Label htmlFor="kb-search-topk">Top K</Label>
                <Input
                  id="kb-search-topk"
                  type="number"
                  min={1}
                  max={20}
                  value={topK}
                  onChange={(event) => setTopK(event.target.value)}
                  disabled={searching}
                />
              </div>
              <Button type="submit" size="sm" className="h-9" disabled={searching}>
                {searching ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    Searching…
                  </>
                ) : (
                  <>
                    <Search className="h-3.5 w-3.5" aria-hidden="true" />
                    Search
                  </>
                )}
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="flex items-center gap-2 text-muted-foreground">
                <input
                  type="checkbox"
                  checked={rerank}
                  onChange={(event) => setRerank(event.target.checked)}
                  disabled={searching}
                  className="h-3.5 w-3.5 rounded border-border"
                />
                Apply local lexical reranker
              </label>
              <Input
                aria-label="Filter by filename"
                placeholder="Filter filename contains…"
                value={filenameFilter}
                onChange={(event) => setFilenameFilter(event.target.value)}
                disabled={searching}
                className="h-8 w-56 text-xs"
              />
            </div>
          </form>

          {searchError ? (
            <div
              role="alert"
              className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
            >
              {searchError}
            </div>
          ) : null}

          {searchResult ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-muted-foreground">
                <span className="flex flex-wrap items-center gap-2">
                  <span>
                    {searchResult.results.length}{" "}
                    {searchResult.results.length === 1 ? "match" : "matches"} · mode:{" "}
                    {searchResult.mode_used ?? "semantic"}
                    {searchResult.reranked ? " · reranked" : ""}
                  </span>
                  {searchResult.insufficient_evidence ? (
                    <Badge variant="outline" className="text-[10px]">
                      insufficient evidence
                    </Badge>
                  ) : null}
                </span>
                <span>{searchResult.duration_ms} ms</span>
              </div>

              {searchResult.results.length === 0 ? (
                <p className="rounded-md border border-dashed border-border bg-muted/20 p-4 text-center text-xs text-muted-foreground">
                  No chunks met the similarity threshold for this query.
                </p>
              ) : (
                <ul className="space-y-2.5">
                  {searchResult.results.map((chunk) => (
                    <li
                      key={chunk.chunk_id}
                      className="space-y-1.5 rounded-md border border-border bg-muted/20 p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium text-foreground">
                            {chunk.source_filename}
                          </span>
                          {chunk.page_number !== null ? (
                            <Badge variant="outline" className="font-mono text-[10px]">
                              p. {chunk.page_number}
                            </Badge>
                          ) : null}
                          <span className="font-mono text-[10px] text-muted-foreground">
                            chunk #{chunk.chunk_index}
                          </span>
                        </div>
                        <Badge variant="accent" className="font-mono text-[10px]">
                          score {chunk.similarity_score.toFixed(3)}
                        </Badge>
                      </div>
                      <p className="whitespace-pre-wrap text-xs leading-relaxed text-foreground">
                        {chunk.text}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
