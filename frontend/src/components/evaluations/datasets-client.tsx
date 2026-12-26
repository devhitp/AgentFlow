"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, evaluationsApi } from "@/lib/api-client";
import type { EvaluationDataset } from "@/types/evaluation";

export function DatasetsClient() {
  const router = useRouter();
  const [datasets, setDatasets] = useState<EvaluationDataset[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      const res = await evaluationsApi.listDatasets();
      setDatasets(res.items);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace("/login?next=/evaluations/datasets");
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load datasets.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    let active = true;
    const run = async () => {
      if (!active) return;
      await load();
    };
    void run();
    return () => {
      active = false;
    };
  }, [load]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const parsedTags = tags
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const created = await evaluationsApi.createDataset({
        name: name.trim(),
        description: description.trim() || null,
        target_type: "agent",
        tags: parsedTags.length > 0 ? parsedTags : undefined,
      });
      setName("");
      setDescription("");
      setTags("");
      router.push(`/evaluations/datasets/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create dataset.");
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (datasetId: string, datasetName: string) => {
    if (deletingId) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm(
        `Delete dataset "${datasetName}"? Historical evaluation runs will be preserved.`
      )
    ) {
      return;
    }
    setDeletingId(datasetId);
    setError(null);
    try {
      await evaluationsApi.deleteDataset(datasetId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete dataset.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <Button variant="ghost" size="sm" className="mb-1 -ml-2" asChild>
            <Link href="/evaluations">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Evaluations
            </Link>
          </Button>
          <h1 className="text-xl font-semibold tracking-tight">Evaluation Datasets</h1>
          <p className="text-sm text-muted-foreground">
            Versioned benchmark inputs and expected outcomes. Deleting a dataset preserves
            historical evaluation runs.
          </p>
        </div>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">New Dataset</CardTitle>
          <CardDescription>Create a container, then add or toggle test cases.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleCreate(e)} className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ds-name">Name</Label>
              <Input
                id="ds-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g., Math & Tool Calling v1"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ds-tags">Tags (comma-separated)</Label>
              <Input
                id="ds-tags"
                value={tags}
                onChange={(e) => setTags(e.target.value)}
                placeholder="math, tools, smoke"
              />
            </div>
            <div className="space-y-1.5 md:col-span-2">
              <Label htmlFor="ds-desc">Description</Label>
              <Textarea
                id="ds-desc"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={2}
                placeholder="Optional scope or rubric notes"
              />
            </div>
            <div className="md:col-span-2">
              <Button type="submit" size="sm" disabled={creating || !name.trim()}>
                {creating ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Create Dataset
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        {loading ? (
          <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Loading datasets…
          </div>
        ) : datasets.length === 0 ? (
          <Card className="md:col-span-2">
            <CardContent className="py-10 text-center text-sm text-muted-foreground">
              No evaluation datasets created yet.
            </CardContent>
          </Card>
        ) : (
          datasets.map((ds) => (
            <Card key={ds.id}>
              <CardHeader className="flex flex-row items-start justify-between gap-2 pb-2">
                <div>
                  <CardTitle className="text-base">{ds.name}</CardTitle>
                  <CardDescription className="text-xs">
                    v{ds.version} · {ds.case_count ?? 0} case(s)
                  </CardDescription>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Delete ${ds.name}`}
                  disabled={deletingId === ds.id}
                  onClick={() => void handleDelete(ds.id, ds.name)}
                >
                  {deletingId === ds.id ? (
                    <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                  ) : (
                    <Trash2 className="h-4 w-4 text-muted-foreground hover:text-destructive" />
                  )}
                </Button>
              </CardHeader>
              <CardContent className="space-y-3">
                {ds.description ? (
                  <p className="text-xs text-muted-foreground">{ds.description}</p>
                ) : null}
                <Button variant="outline" size="sm" asChild>
                  <Link href={`/evaluations/datasets/${ds.id}`}>Manage Cases</Link>
                </Button>
              </CardContent>
            </Card>
          ))
        )}
      </div>
    </div>
  );
}
