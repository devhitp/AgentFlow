"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { Menu, User } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { authApi } from "@/lib/api-client";
import { APP_CONFIG } from "@/lib/config";
import type { UserProfile } from "@/types/agent";

import { SidebarNav } from "./sidebar-nav";
import { ThemeDropdown } from "./theme-dropdown";

interface TopBarProps {
  pageTitle: string;
}

export function TopBar({ pageTitle }: TopBarProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [user, setUser] = useState<UserProfile | null>(null);

  useEffect(() => {
    authApi
      .me()
      .then((data) => setUser(data))
      .catch(() => setUser(null));
  }, []);

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between border-b border-border bg-background/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/80 sm:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <Sheet open={mobileMenuOpen} onOpenChange={setMobileMenuOpen}>
          <SheetTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              aria-label="Open navigation menu"
            >
              <Menu className="h-4 w-4" />
            </Button>
          </SheetTrigger>
          <SheetContent>
            <SheetTitle>{APP_CONFIG.name} Navigation</SheetTitle>
            <Suspense fallback={<div className="h-full w-full bg-sidebar" />}>
              <SidebarNav onNavigate={() => setMobileMenuOpen(false)} />
            </Suspense>
          </SheetContent>
        </Sheet>

        <div className="flex min-w-0 items-center gap-2 text-sm">
          <span className="hidden text-muted-foreground sm:inline">Workspace</span>
          <span className="hidden text-muted-foreground/50 sm:inline">/</span>
          <span className="truncate font-medium text-foreground">{pageTitle}</span>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <ThemeDropdown />
        <Button asChild variant="outline" size="sm" className="h-7 px-2.5 text-xs">
          <Link href="/login" className="flex items-center gap-1.5">
            <User className="h-3 w-3" aria-hidden="true" />
            <span className="max-w-[120px] truncate">
              {user ? user.email : "Account"}
            </span>
          </Link>
        </Button>
        <Badge variant="outline" className="hidden font-mono text-[11px] sm:inline-flex">
          env: {APP_CONFIG.environment}
        </Badge>
        <Badge variant="accent" className="text-[11px]">
          <span className="h-1.5 w-1.5 rounded-full bg-accent-brand" aria-hidden="true" />
          {APP_CONFIG.sprintLabel}
        </Badge>
      </div>
    </header>
  );
}
