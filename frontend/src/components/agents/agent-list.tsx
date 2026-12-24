"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Bot, Lock, Plus } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiClientError, agentsApi } from "@/lib/api-client";
import type { Agent } from "@/types/agent";

const PAGE_LIMIT = 20;

export function AgentListClient() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [unauthenticated, setUnauthenticated] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    agentsApi
      .list({ limit: PAGE_LIMIT, offset: 0 })
      .then((response) => {
        if (!active) return;
        setAgents(response.items);
        setTotal(response.total);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiClientError && error.status === 401) {
          setUnauthenticated(true);
        } else if (error instanceof ApiClientError) {
          setErrorMessage(error.message);
        } else {
          setErrorMessage("Failed to load agents.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-busy="true">
        {Array.from({ length: 3 }).map((_, idx) => (
          <Card key={idx}>
            <CardHeader className="space-y-2">
              <div className="h-4 w-32 animate-pulse rounded bg-muted" />
              <div className="h-3 w-full animate-pulse rounded bg-muted" />
            </CardHeader>
            <CardContent className="space-y-2">
              <div className="h-6 w-24 animate-pulse rounded bg-muted" />
            </CardContent>
          </Card>
        ))}
      </div>
    );
  }

  if (unauthenticated) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center justify-center px-6 py-14 text-center">
          <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-border bg-muted/40 text-muted-foreground">
            <Lock className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="text-sm font-medium text-foreground">Sign in required</p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            Agents are scoped strictly to your authenticated account. Sign in to create and
            configure your agents.
          </p>
          <Button asChild size="sm" className="mt-4">
            <Link href="/login">Sign in or register</Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  if (errorMessage) {
    return (
      <Card className="border-red-500/30">
        <CardHeader>
          <CardTitle className="text-red-600 dark:text-red-400">Unable to load agents</CardTitle>
          <CardDescription>{errorMessage}</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  if (agents.length === 0) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center justify-center rounded-md border border-dashed border-border bg-muted/20 px-6 py-14 text-center">
          <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-border bg-background text-muted-foreground">
            <Bot className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="text-sm font-medium text-foreground">No agents configured yet</p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            Create your first agent definition with a system prompt, provider, and model
            parameters.
          </p>
          <Button asChild size="sm" className="mt-4">
            <Link href="/agents/new">
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              New agent
            </Link>
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>
          Showing {agents.length} of {total} {total === 1 ? "agent" : "agents"}
        </span>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {agents.map((agent) => (
          <Card
            key={agent.id}
            className="flex flex-col justify-between transition-colors hover:border-foreground/25"
          >
            <CardHeader className="space-y-2 pb-3">
              <div className="flex items-start justify-between gap-2">
                <CardTitle className="truncate text-sm font-semibold">{agent.name}</CardTitle>
                <Badge variant={agent.is_active ? "accent" : "outline"} className="shrink-0">
                  {agent.is_active ? "Active" : "Inactive"}
                </Badge>
              </div>
              <CardDescription className="line-clamp-2 min-h-[2.25rem]">
                {agent.description ?? "No description provided."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                <Badge variant="neutral" className="font-mono text-[10px]">
                  {agent.provider}
                </Badge>
                <Badge variant="outline" className="max-w-[160px] truncate font-mono text-[10px]">
                  {agent.model_name}
                </Badge>
                <span className="ml-auto text-[10px]">
                  T={agent.temperature} · {agent.max_tokens} tok
                </span>
              </div>

              <div className="flex justify-end border-t border-border pt-3">
                <Link
                  href={`/agents/${agent.id}`}
                  className="inline-flex items-center gap-1 text-xs font-medium text-foreground hover:text-accent-brand"
                >
                  Configure
                  <ArrowRight className="h-3 w-3" aria-hidden="true" />
                </Link>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
