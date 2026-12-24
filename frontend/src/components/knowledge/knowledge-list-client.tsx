"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Database,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, knowledgeApi } from "@/lib/api-client";
import type { EmbeddingStatus, KnowledgeBase } from "@/types/knowledge";

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function KnowledgeListClient() {
  const router = useRouter();
  const [items, setItems] = useState<KnowledgeBase[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [embeddingStatus, setEmbeddingStatus] = useState<EmbeddingStatus | null>(null);
  const [checkingEmbed, setCheckingEmbed] = useState(true);

  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const [deletingId, setDeletingId] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const response = await knowledgeApi.listBases({ limit: 50, offset: 0 });
      setItems(response.items);
      setTotal(response.total);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to load knowledge bases."
      );
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    let active = true;
    knowledgeApi
      .listBases({ limit: 50, offset: 0 })
      .then((response) => {
        if (!active) return;
        setItems(response.items);
        setTotal(response.total);
        setErrorMessage(null);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          router.push("/login");
          return;
        }
        setErrorMessage(
          error instanceof ApiClientError ? error.message : "Failed to load knowledge bases."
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
      })
      .finally(() => {
        if (active) setCheckingEmbed(false);
      });

    return () => {
      active = false;
    };
  }, [router]);

  async function handleCreate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = name.trim();
    if (!trimmedName) {
      setCreateError("Knowledge base name is required.");
      return;
    }

    setCreating(true);
    setCreateError(null);
    try {
      const created = await knowledgeApi.createBase({
        name: trimmedName,
        description: description.trim() || null,
      });
      setName("");
      setDescription("");
      setCreateOpen(false);
      router.push(`/knowledge/${created.id}`);
    } catch (error) {
      if (error instanceof ApiClientError && error.status === 401) {
        router.push("/login");
        return;
      }
      setCreateError(
        error instanceof ApiClientError ? error.message : "Failed to create knowledge base."
      );
    } finally {
      setCreating(false);
    }
  }

  async function handleDelete(kb: KnowledgeBase) {
    if (!window.confirm(`Delete knowledge base "${kb.name}" and all its documents?`)) {
      return;
    }
    setDeletingId(kb.id);
    setErrorMessage(null);
    try {
      await knowledgeApi.deleteBase(kb.id);
      setItems((prev) => prev.filter((item) => item.id !== kb.id));
      setTotal((prev) => Math.max(0, prev - 1));
    } catch (error) {
      setErrorMessage(
        error instanceof ApiClientError ? error.message : "Failed to delete knowledge base."
      );
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
            Knowledge Bases
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Upload PDF, TXT, and Markdown documents for owner-scoped semantic retrieval (RAG).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void loadList()}
            disabled={loading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            Refresh
          </Button>
          <Dialog open={createOpen} onOpenChange={setCreateOpen}>
            <DialogTrigger asChild>
              <Button size="sm">
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                New Knowledge Base
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>Create Knowledge Base</DialogTitle>
                <DialogDescription>
                  Organize documents into an isolated collection that agents can explicitly bind to.
                </DialogDescription>
              </DialogHeader>
              <form onSubmit={handleCreate} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="kb-name">Name</Label>
                  <Input
                    id="kb-name"
                    placeholder="Product Documentation"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    disabled={creating}
                    maxLength={120}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="kb-description">Description</Label>
                  <Textarea
                    id="kb-description"
                    placeholder="Internal architecture notes, runbooks, or reference PDFs."
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    disabled={creating}
                    maxLength={500}
                    rows={3}
                  />
                </div>
                {createError ? (
                  <p role="alert" className="text-xs text-red-600 dark:text-red-400">
                    {createError}
                  </p>
                ) : null}
                <DialogFooter>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setCreateOpen(false)}
                    disabled={creating}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" size="sm" disabled={creating}>
                    {creating ? (
                      <>
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                        Creating…
                      </>
                    ) : (
                      "Create"
                    )}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
      </div>

      <Card className="border-border bg-muted/20">
        <CardContent className="flex flex-col gap-2 py-3.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Database className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              Vector retrieval requires PostgreSQL with{" "}
              <code className="font-mono text-foreground">pgvector</code> and an installed
              embedding model.
            </span>
          </div>
          {checkingEmbed ? (
            <Badge variant="outline" className="w-fit text-[10px]">
              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
              Checking embeddings
            </Badge>
          ) : embeddingStatus?.status === "connected" && embeddingStatus.model_available ? (
            <Badge variant="accent" className="w-fit text-[10px]">
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              {embeddingStatus.model} ready ({embeddingStatus.dimensions}d)
            </Badge>
          ) : embeddingStatus?.status === "connected" ? (
            <Badge
              variant="outline"
              className="w-fit border-amber-500/40 bg-amber-500/10 text-[10px] text-amber-700 dark:text-amber-300"
            >
              <AlertCircle className="h-3 w-3" aria-hidden="true" />
              Model &quot;{embeddingStatus.model}&quot; not installed
            </Badge>
          ) : (
            <Badge
              variant="outline"
              className="w-fit border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
            >
              <AlertCircle className="h-3 w-3" aria-hidden="true" />
              Embedding provider disconnected
            </Badge>
          )}
        </CardContent>
      </Card>

      {errorMessage ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {errorMessage}
        </div>
      ) : null}

      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
          {Array.from({ length: 3 }).map((_, idx) => (
            <Card key={idx}>
              <CardHeader className="space-y-2">
                <div className="h-4 w-36 animate-pulse rounded bg-muted" />
                <div className="h-3 w-52 animate-pulse rounded bg-muted" />
              </CardHeader>
              <CardContent>
                <div className="h-8 w-full animate-pulse rounded bg-muted" />
              </CardContent>
            </Card>
          ))}
        </div>
      ) : items.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-border bg-muted/40 text-muted-foreground">
              <BookOpen className="h-5 w-5" aria-hidden="true" />
            </div>
            <p className="text-sm font-medium text-foreground">No knowledge bases yet</p>
            <p className="mt-1 max-w-sm text-xs text-muted-foreground">
              Create your first knowledge base to ingest PDF, TXT, or Markdown files and ground
              agent responses with cited excerpts.
            </p>
            <Button size="sm" className="mt-4" onClick={() => setCreateOpen(true)}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Create Knowledge Base
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((kb) => (
              <Card key={kb.id} className="flex flex-col">
                <CardHeader className="space-y-1.5 pb-3">
                  <div className="flex items-start justify-between gap-2">
                    <CardTitle className="truncate text-sm">
                      <Link href={`/knowledge/${kb.id}`} className="hover:underline">
                        {kb.name}
                      </Link>
                    </CardTitle>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-7 w-7 p-0 text-muted-foreground hover:text-red-600 dark:hover:text-red-400"
                      onClick={() => void handleDelete(kb)}
                      disabled={deletingId === kb.id}
                      aria-label={`Delete ${kb.name}`}
                    >
                      {deletingId === kb.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                    </Button>
                  </div>
                  <CardDescription className="line-clamp-2 min-h-[32px]">
                    {kb.description || "No description provided."}
                  </CardDescription>
                </CardHeader>
                <CardContent className="mt-auto space-y-3 pt-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="neutral" className="font-mono text-[10px]">
                      {kb.document_count} {kb.document_count === 1 ? "doc" : "docs"}
                    </Badge>
                    {kb.completed_documents > 0 ? (
                      <Badge variant="accent" className="text-[10px]">
                        {kb.completed_documents} indexed
                      </Badge>
                    ) : null}
                    {kb.failed_documents > 0 ? (
                      <Badge
                        variant="outline"
                        className="border-red-500/30 bg-red-500/10 text-[10px] text-red-700 dark:text-red-300"
                      >
                        {kb.failed_documents} failed
                      </Badge>
                    ) : null}
                    {kb.processing_documents > 0 ? (
                      <Badge variant="outline" className="text-[10px]">
                        {kb.processing_documents} processing
                      </Badge>
                    ) : null}
                  </div>
                  <div className="flex items-center justify-between border-t border-border pt-3 text-[11px] text-muted-foreground">
                    <span>Updated {formatDate(kb.updated_at)}</span>
                    <Link
                      href={`/knowledge/${kb.id}`}
                      className="font-medium text-foreground hover:underline"
                    >
                      Manage →
                    </Link>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            {total} {total === 1 ? "knowledge base" : "knowledge bases"} total
          </p>
        </div>
      )}
    </div>
  );
}
