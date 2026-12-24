"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, LogOut, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiClientError, authApi } from "@/lib/api-client";
import type { UserProfile } from "@/types/agent";

type AuthMode = "login" | "register";

export function AuthPanel() {
  const router = useRouter();
  const [mode, setMode] = useState<AuthMode>("login");
  const [currentUser, setCurrentUser] = useState<UserProfile | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    authApi
      .me()
      .then((user) => {
        if (active) setCurrentUser(user);
      })
      .catch(() => {
        if (active) setCurrentUser(null);
      })
      .finally(() => {
        if (active) setCheckingSession(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setStatusMessage(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setErrorMessage("Please enter a valid email address.");
      return;
    }
    if (mode === "register" && password.length < 8) {
      setErrorMessage("Password must be at least 8 characters long.");
      return;
    }
    if (mode === "login" && password.length === 0) {
      setErrorMessage("Please enter your password.");
      return;
    }

    setSubmitting(true);
    try {
      if (mode === "register") {
        await authApi.register({ email: trimmedEmail, password });
        await authApi.login({ email: trimmedEmail, password });
        setStatusMessage("Account created and signed in.");
      } else {
        await authApi.login({ email: trimmedEmail, password });
      }
      const profile = await authApi.me();
      setCurrentUser(profile);
      setPassword("");
      router.push("/agents");
    } catch (error) {
      if (error instanceof ApiClientError) {
        setErrorMessage(error.message);
      } else {
        setErrorMessage("Unable to complete authentication request.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogout() {
    setErrorMessage(null);
    setStatusMessage(null);
    setSubmitting(true);
    try {
      await authApi.logout();
      setCurrentUser(null);
      setStatusMessage("Signed out.");
    } catch {
      setErrorMessage("Unable to sign out right now.");
    } finally {
      setSubmitting(false);
    }
  }

  if (checkingSession) {
    return (
      <Card className="mx-auto max-w-md">
        <CardHeader>
          <CardTitle>Checking session…</CardTitle>
          <CardDescription>Verifying your secure HttpOnly session cookie.</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="h-9 w-full animate-pulse rounded-md bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (currentUser) {
    return (
      <Card className="mx-auto max-w-md">
        <CardHeader className="space-y-2">
          <div className="flex items-center justify-between">
            <CardTitle>Active Session</CardTitle>
            <Badge variant="accent">
              <ShieldCheck className="h-3 w-3" aria-hidden="true" />
              Signed in
            </Badge>
          </div>
          <CardDescription>
            Authenticated via an HttpOnly session cookie managed by the Next.js server bridge.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-md border border-border bg-muted/40 p-3.5 text-sm">
            <p className="font-medium text-foreground">{currentUser.email}</p>
            <p className="mt-1 font-mono text-[11px] text-muted-foreground">
              id: {currentUser.id}
            </p>
          </div>

          {errorMessage ? (
            <p role="alert" className="text-xs text-red-600 dark:text-red-400">
              {errorMessage}
            </p>
          ) : null}
          {statusMessage ? (
            <p className="text-xs text-accent-brand">{statusMessage}</p>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <Button asChild size="sm">
              <Link href="/agents">
                Manage Agents
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={submitting}
              onClick={handleLogout}
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              Sign out
            </Button>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className="mx-auto max-w-md">
      <CardHeader className="space-y-1.5">
        <CardTitle>{mode === "login" ? "Sign in to AgentFlow" : "Create an account"}</CardTitle>
        <CardDescription>
          Access tokens are stored exclusively in an HttpOnly cookie — never in browser
          localStorage.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div
          className="grid grid-cols-2 rounded-md border border-border bg-muted/40 p-1"
          role="tablist"
          aria-label="Authentication mode"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === "login"}
            onClick={() => {
              setMode("login");
              setErrorMessage(null);
            }}
            className={`rounded px-3 py-1.5 text-xs font-medium transition-colors ${
              mode === "login"
                ? "bg-background text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Sign in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "register"}
            onClick={() => {
              setMode("register");
              setErrorMessage(null);
            }}
            className={`rounded px-3 py-1.5 text-xs font-medium transition-colors ${
              mode === "register"
                ? "bg-background text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Register
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <div className="space-y-1.5">
            <Label htmlFor="auth-email">Email</Label>
            <Input
              id="auth-email"
              type="email"
              autoComplete="email"
              placeholder="developer@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={submitting}
              required
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="auth-password">Password</Label>
            <Input
              id="auth-password"
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              placeholder={mode === "register" ? "At least 8 characters" : "Enter your password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={submitting}
              required
            />
          </div>

          {errorMessage ? (
            <div
              role="alert"
              className="rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-700 dark:text-red-300"
            >
              {errorMessage}
            </div>
          ) : null}

          {statusMessage ? (
            <p className="text-xs text-accent-brand">{statusMessage}</p>
          ) : null}

          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting
              ? mode === "login"
                ? "Signing in…"
                : "Creating account…"
              : mode === "login"
                ? "Sign in"
                : "Create account"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
