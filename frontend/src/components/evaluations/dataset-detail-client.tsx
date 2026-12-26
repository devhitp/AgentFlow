"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Plus, Trash2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiClientError, evaluationsApi } from "@/lib/api-client";
import type { EvaluationCase, EvaluationDataset } from "@/types/evaluation";

export function DatasetDetailClient({ datasetId }: { datasetId: string }) {
  const router = useRouter();
  const [dataset, setDataset] = useState<EvaluationDataset | null>(null);
  const [cases, setCases] = useState<EvaluationCase[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deletingCaseId, setDeletingCaseId] = useState<string | null>(null);

  const [caseKey, setCaseKey] = useState("");
  const [category, setCategory] = useState("");
  const [inputMsg, setInputMsg] = useState("");
  const [expectedOutput, setExpectedOutput] = useState("");
  const [expectedTools, setExpectedTools] = useState("");

  const load = useCallback(async () => {
    setError(null);
    try {
      const [ds, cs] = await Promise.all([
        evaluationsApi.getDataset(datasetId),
        evaluationsApi.listCases(datasetId),
      ]);
      setDataset(ds);
      setCases(cs.items);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        router.replace(`/login?next=/evaluations/datasets/${datasetId}`);
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load dataset.");
    } finally {
      setLoading(false);
    }
  }, [datasetId, router]);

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

  const handleAddCase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!caseKey.trim() || !inputMsg.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const tools = expectedTools
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      await evaluationsApi.addCases(datasetId, [
        {
          case_key: caseKey.trim(),
          category: category.trim() || null,
          input_message: inputMsg.trim(),
          expected_output: expectedOutput.trim() || null,
          expected_tools: tools.length > 0 ? tools : null,
        },
      ]);
      setCaseKey("");
      setCategory("");
      setInputMsg("");
      setExpectedOutput("");
      setExpectedTools("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add test case.");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleActive = async (c: EvaluationCase) => {
    try {
      await evaluationsApi.updateCase(datasetId, c.id, { is_active: !c.is_active });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update case.");
    }
  };

  const handleDeleteCase = async (caseId: string, key: string) => {
    if (deletingCaseId) return;
    if (
      typeof window !== "undefined" &&
      !window.confirm(`Delete test case "${key}"? Historical case results will be preserved.`)
    ) {
      return;
    }
    setDeletingCaseId(caseId);
    try {
      await evaluationsApi.deleteCase(datasetId, caseId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete case.");
    } finally {
      setDeletingCaseId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <Button variant="ghost" size="sm" className="mb-1 -ml-2" asChild>
          <Link href="/evaluations/datasets">
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Datasets
          </Link>
        </Button>
        <h1 className="text-xl font-semibold tracking-tight">{dataset?.name ?? "Dataset"}</h1>
        <p className="text-sm text-muted-foreground">
          {dataset ? `Version ${dataset.version} · ${cases.length} test case(s)` : "Loading…"}
        </p>
      </div>

      {error ? (
        <Card className="border-red-500/40 bg-red-500/5">
          <CardContent className="p-4 text-sm text-red-700 dark:text-red-300">{error}</CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Add Test Case</CardTitle>
          <CardDescription>
            Each case is frozen into the run snapshot when an evaluation is submitted.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleAddCase(e)} className="grid gap-4 md:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="case-key">Case Key</Label>
              <Input
                id="case-key"
                value={caseKey}
                onChange={(e) => setCaseKey(e.target.value)}
                placeholder="math_001"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="case-cat">Category</Label>
              <Input
                id="case-cat"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder="arithmetic"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="case-tools">Expected Tools (comma-separated)</Label>
              <Input
                id="case-tools"
                value={expectedTools}
                onChange={(e) => setExpectedTools(e.target.value)}
                placeholder="calculator"
              />
            </div>
            <div className="space-y-1.5 md:col-span-3">
              <Label htmlFor="case-input">Input Message</Label>
              <Textarea
                id="case-input"
                value={inputMsg}
                onChange={(e) => setInputMsg(e.target.value)}
                rows={2}
                placeholder="What is 6 * 7?"
                required
              />
            </div>
            <div className="space-y-1.5 md:col-span-3">
              <Label htmlFor="case-expected">Expected Output</Label>
              <Textarea
                id="case-expected"
                value={expectedOutput}
                onChange={(e) => setExpectedOutput(e.target.value)}
                rows={2}
                placeholder="42"
              />
            </div>
            <div className="md:col-span-3">
              <Button type="submit" size="sm" disabled={saving || !caseKey.trim() || !inputMsg.trim()}>
                {saving ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Add Case
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Test Cases</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              Loading cases…
            </div>
          ) : cases.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              No cases yet. Add at least one active test case above.
            </p>
          ) : (
            <div className="space-y-3">
              {cases.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-wrap items-start justify-between gap-3 rounded-md border p-3"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-medium">{c.case_key}</span>
                      {c.category ? (
                        <Badge variant="outline" className="text-[10px]">
                          {c.category}
                        </Badge>
                      ) : null}
                      {!c.is_active ? (
                        <Badge variant="outline" className="text-[10px] text-muted-foreground">
                          inactive
                        </Badge>
                      ) : null}
                    </div>
                    <p className="text-sm">{c.input_message}</p>
                    {c.expected_output ? (
                      <p className="text-xs text-muted-foreground">
                        Expected: <span className="font-mono">{c.expected_output}</span>
                      </p>
                    ) : null}
                    {c.expected_tools_json?.length ? (
                      <p className="text-xs text-muted-foreground">
                        Tools: {c.expected_tools_json.join(", ")}
                      </p>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => void handleToggleActive(c)}
                    >
                      {c.is_active ? "Disable" : "Enable"}
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${c.case_key}`}
                      disabled={deletingCaseId === c.id}
                      onClick={() => void handleDeleteCase(c.id, c.case_key)}
                    >
                      {deletingCaseId === c.id ? (
                        <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
                      ) : (
                        <Trash2 className="h-4 w-4 text-muted-foreground hover:text-destructive" />
                      )}
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
