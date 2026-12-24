"use client";

import { useState } from "react";
import { Menu } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { APP_CONFIG } from "@/lib/config";

import { SidebarNav } from "./sidebar-nav";

interface TopBarProps {
  pageTitle: string;
}

export function TopBar({ pageTitle }: TopBarProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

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
            <SidebarNav onNavigate={() => setMobileMenuOpen(false)} />
          </SheetContent>
        </Sheet>

        <div className="flex min-w-0 items-center gap-2 text-sm">
          <span className="hidden text-muted-foreground sm:inline">
            Workspace
          </span>
          <span className="hidden text-muted-foreground/50 sm:inline">/</span>
          <span className="truncate font-medium text-foreground">
            {pageTitle}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2">
        <Badge variant="outline" className="hidden font-mono text-[11px] sm:inline-flex">
          env: {APP_CONFIG.environment}
        </Badge>
        <Badge variant="accent" className="text-[11px]">
          <span
            className="h-1.5 w-1.5 rounded-full bg-accent-brand"
            aria-hidden="true"
          />
          {APP_CONFIG.sprintLabel}
        </Badge>
      </div>
    </header>
  );
}
