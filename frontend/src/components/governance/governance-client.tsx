"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Building2, Loader2, Plus, Shield, Trash2, Users } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type OrgRole = "owner" | "admin" | "developer" | "viewer";

interface Organization {
  id: string;
  name: string;
  slug: string;
  role: OrgRole;
  permissions: string[];
  max_agents: number;
  max_workflows: number;
  max_daily_executions: number;
  allowed_providers: string[] | null;
}

interface OrgMember {
  id: string;
  organization_id: string;
  user_id: string;
  email: string;
  role: OrgRole;
  created_at: string;
}

interface UsageSummary {
  member_count: number;
  agents_used: number;
  max_agents: number;
  workflows_used: number;
  max_workflows: number;
  daily_executions_used: number;
  max_daily_executions: number;
}

interface AuditLogEntry {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
}

function getCsrfTokenFromCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|; )\s*agentflow_csrf=([^;]*)/);
  return match ? match[1] : null;
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const headers = new Headers(init?.headers);
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = getCsrfTokenFromCookie();
    if (csrf) headers.set("x-agentflow-csrf", csrf);
  }
  const res = await fetch(url, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (res.status === 401) {
    throw new Error("UNAUTHORIZED");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
    throw new Error(body.error?.message ?? `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

function QuotaBar({ label, used, limit }: { label: string; used: number; limit: number }) {
  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-mono text-foreground">
          {used} / {limit}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
        <div
          className="h-full rounded-full bg-primary transition-all"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function GovernanceClient() {
  const router = useRouter();
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [selectedOrgId, setSelectedOrgId] = useState<string>("");
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newName, setNewName] = useState("");
  const [newSlug, setNewSlug] = useState("");
  const [creating, setCreating] = useState(false);

  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState<OrgRole>("developer");
  const [addingMember, setAddingMember] = useState(false);

  const selectedOrg = orgs.find((o) => o.id === selectedOrgId) ?? null;
  const canManageMembers = selectedOrg?.permissions.includes("member:manage") ?? false;
  const canReadAudit = selectedOrg?.permissions.includes("audit:read") ?? false;

  const loadOrgDetails = useCallback(
    async (org: Organization) => {
      try {
        const [memList, usageData] = await Promise.all([
          fetchJson<OrgMember[]>(`/api/organizations/${org.id}/members`),
          fetchJson<UsageSummary>(`/api/organizations/${org.id}/usage`),
        ]);
        setMembers(memList);
        setUsage(usageData);
        if (org.permissions.includes("audit:read")) {
          const auditRes = await fetchJson<{ items: AuditLogEntry[] }>(
            `/api/organizations/${org.id}/audit-logs?limit=25`
          );
          setAuditLogs(auditRes.items);
        } else {
          setAuditLogs([]);
        }
      } catch (err) {
        if (err instanceof Error && err.message === "UNAUTHORIZED") {
          router.replace("/login?next=/governance");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load organization details.");
      }
    },
    [router]
  );

  useEffect(() => {
    let active = true;
    fetchJson<Organization[]>("/api/organizations")
      .then((list) => {
        if (!active) return;
        setOrgs(list);
        setSelectedOrgId((prev) =>
          prev && list.some((o) => o.id === prev) ? prev : (list[0]?.id ?? "")
        );
        setError(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof Error && err.message === "UNAUTHORIZED") {
          router.replace("/login?next=/governance");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load organizations.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [router]);

  useEffect(() => {
    if (!selectedOrg) return;
    let active = true;
    Promise.all([
      fetchJson<OrgMember[]>(`/api/organizations/${selectedOrg.id}/members`),
      fetchJson<UsageSummary>(`/api/organizations/${selectedOrg.id}/usage`),
      selectedOrg.permissions.includes("audit:read")
        ? fetchJson<{ items: AuditLogEntry[] }>(
            `/api/organizations/${selectedOrg.id}/audit-logs?limit=25`
          )
        : Promise.resolve({ items: [] as AuditLogEntry[] }),
    ])
      .then(([memList, usageData, auditRes]) => {
        if (!active) return;
        setMembers(memList);
        setUsage(usageData);
        setAuditLogs(auditRes.items);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof Error && err.message === "UNAUTHORIZED") {
          router.replace("/login?next=/governance");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load organization details.");
      });
    return () => {
      active = false;
    };
  }, [selectedOrg, router]);

  async function handleCreateOrg(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreating(true);
    setError(null);
    try {
      const created = await fetchJson<Organization>("/api/organizations", {
        method: "POST",
        body: JSON.stringify({ name: newName.trim(), slug: newSlug.trim().toLowerCase() }),
      });
      setNewName("");
      setNewSlug("");
      setOrgs((prev) => [created, ...prev]);
      setSelectedOrgId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create organization.");
    } finally {
      setCreating(false);
    }
  }

  async function handleAddMember(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedOrg) return;
    setAddingMember(true);
    setError(null);
    try {
      await fetchJson<OrgMember>(`/api/organizations/${selectedOrg.id}/members`, {
        method: "POST",
        body: JSON.stringify({ email: memberEmail.trim(), role: memberRole }),
      });
      setMemberEmail("");
      await loadOrgDetails(selectedOrg);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add member.");
    } finally {
      setAddingMember(false);
    }
  }

  async function handleRoleChange(memberId: string, role: OrgRole) {
    if (!selectedOrg) return;
    setError(null);
    try {
      await fetchJson<OrgMember>(`/api/organizations/${selectedOrg.id}/members/${memberId}`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      });
      await loadOrgDetails(selectedOrg);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update role.");
    }
  }

  async function handleRemoveMember(member: OrgMember) {
    if (!selectedOrg) return;
    if (!window.confirm(`Remove ${member.email} from ${selectedOrg.name}?`)) return;
    setError(null);
    try {
      await fetchJson<void>(`/api/organizations/${selectedOrg.id}/members/${member.id}`, {
        method: "DELETE",
      });
      await loadOrgDetails(selectedOrg);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove member.");
    }
  }

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        Loading organizations…
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-foreground">
            Enterprise Governance
          </h1>
          <p className="text-sm text-muted-foreground">
            Manage organizations, RBAC roles, usage quotas, and security audit logs.
          </p>
        </div>
        {orgs.length > 0 ? (
          <select
            aria-label="Select organization"
            value={selectedOrgId}
            onChange={(e) => setSelectedOrgId(e.target.value)}
            className="h-9 rounded-md border border-input bg-background px-3 text-sm"
          >
            {orgs.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name} ({o.role})
              </option>
            ))}
          </select>
        ) : null}
      </div>

      {error ? (
        <div
          role="alert"
          className="rounded-md border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-700 dark:text-red-300"
        >
          {error}
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm">
            <Building2 className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            Create Organization
          </CardTitle>
          <CardDescription>
            Create a tenant boundary with role-based access control and quota tracking.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreateOrg} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1 space-y-1.5">
              <Label htmlFor="org-name">Name</Label>
              <Input
                id="org-name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Acme AI Engineering"
                required
              />
            </div>
            <div className="flex-1 space-y-1.5">
              <Label htmlFor="org-slug">Slug</Label>
              <Input
                id="org-slug"
                value={newSlug}
                onChange={(e) => setNewSlug(e.target.value)}
                placeholder="acme-ai"
                required
              />
            </div>
            <Button type="submit" size="sm" className="h-9" disabled={creating}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              {creating ? "Creating…" : "Create"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {selectedOrg ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center justify-between text-sm">
                <span className="flex items-center gap-2">
                  <Shield className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                  Usage &amp; Quotas
                </span>
                <Badge variant="outline" className="text-[10px]">
                  {selectedOrg.role}
                </Badge>
              </CardTitle>
              <CardDescription>{selectedOrg.slug}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {usage ? (
                <>
                  <QuotaBar label="Agents" used={usage.agents_used} limit={usage.max_agents} />
                  <QuotaBar
                    label="Workflows"
                    used={usage.workflows_used}
                    limit={usage.max_workflows}
                  />
                  <QuotaBar
                    label="Daily Executions (24h)"
                    used={usage.daily_executions_used}
                    limit={usage.max_daily_executions}
                  />
                  <p className="text-xs text-muted-foreground">
                    Members: {usage.member_count}
                  </p>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">Loading usage…</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <Users className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                Members ({members.length})
              </CardTitle>
              <CardDescription>
                Roles are enforced server-side across all organization endpoints.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {canManageMembers ? (
                <form onSubmit={handleAddMember} className="flex flex-wrap gap-2">
                  <Input
                    type="email"
                    value={memberEmail}
                    onChange={(e) => setMemberEmail(e.target.value)}
                    placeholder="user@example.com"
                    className="h-8 flex-1 text-xs"
                    required
                  />
                  <select
                    aria-label="Member role"
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value as OrgRole)}
                    className="h-8 rounded-md border border-input bg-background px-2 text-xs"
                  >
                    <option value="viewer">viewer</option>
                    <option value="developer">developer</option>
                    <option value="admin">admin</option>
                    <option value="owner">owner</option>
                  </select>
                  <Button type="submit" size="sm" className="h-8" disabled={addingMember}>
                    Add
                  </Button>
                </form>
              ) : null}

              <ul className="divide-y divide-border rounded-md border border-border">
                {members.map((m) => (
                  <li key={m.id} className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
                    <span className="truncate font-medium text-foreground">{m.email}</span>
                    <div className="flex items-center gap-2">
                      {canManageMembers ? (
                        <>
                          <select
                            aria-label={`Role for ${m.email}`}
                            value={m.role}
                            onChange={(e) => void handleRoleChange(m.id, e.target.value as OrgRole)}
                            className="h-7 rounded border border-input bg-background px-1.5 text-[11px]"
                          >
                            <option value="viewer">viewer</option>
                            <option value="developer">developer</option>
                            <option value="admin">admin</option>
                            <option value="owner">owner</option>
                          </select>
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="h-7 w-7 text-muted-foreground hover:text-red-600"
                            aria-label={`Remove ${m.email}`}
                            onClick={() => void handleRemoveMember(m)}
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                          </Button>
                        </>
                      ) : (
                        <Badge variant="outline" className="text-[10px]">
                          {m.role}
                        </Badge>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          {canReadAudit ? (
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="text-sm">Audit Logs</CardTitle>
                <CardDescription>
                  Append-only sanitized record of membership, role, and governance changes.
                </CardDescription>
              </CardHeader>
              <CardContent>
                {auditLogs.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No audit events recorded yet.</p>
                ) : (
                  <div className="overflow-x-auto rounded-md border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                        <tr>
                          <th className="px-3 py-2 font-medium">Action</th>
                          <th className="px-3 py-2 font-medium">Resource</th>
                          <th className="px-3 py-2 font-medium">Metadata</th>
                          <th className="px-3 py-2 font-medium">Timestamp</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {auditLogs.map((log) => (
                          <tr key={log.id}>
                            <td className="px-3 py-2 font-mono text-[11px]">{log.action}</td>
                            <td className="px-3 py-2 text-muted-foreground">{log.resource_type}</td>
                            <td className="px-3 py-2 font-mono text-[10px] text-muted-foreground">
                              {log.metadata_json ? JSON.stringify(log.metadata_json) : "—"}
                            </td>
                            <td className="px-3 py-2 text-[11px] text-muted-foreground">
                              {new Date(log.created_at).toLocaleString()}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
