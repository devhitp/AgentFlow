import { CheckCircle2, CircleDashed } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { APP_CONFIG } from "@/lib/config";
import { PLATFORM_READINESS_ITEMS } from "@/lib/navigation";

export function FoundationStatusPanel() {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="space-y-1 pb-4">
        <CardTitle>Platform Foundation</CardTitle>
        <CardDescription>
          Current component status for {APP_CONFIG.name} {APP_CONFIG.sprintLabel}.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col justify-between gap-4">
        <ul className="divide-y divide-border rounded-md border border-border">
          {PLATFORM_READINESS_ITEMS.map((item) => {
            const isReady = item.state === "ready";
            return (
              <li
                key={item.id}
                className="flex items-start justify-between gap-3 px-3.5 py-3"
              >
                <div className="flex min-w-0 items-start gap-2.5">
                  {isReady ? (
                    <CheckCircle2
                      className="mt-0.5 h-4 w-4 shrink-0 text-accent-brand"
                      aria-hidden="true"
                    />
                  ) : (
                    <CircleDashed
                      className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground/70"
                      aria-hidden="true"
                    />
                  )}
                  <div className="min-w-0 space-y-0.5">
                    <p className="text-xs font-medium text-foreground">
                      {item.name}
                    </p>
                    <p className="text-[11px] leading-relaxed text-muted-foreground">
                      {item.detail}
                    </p>
                  </div>
                </div>
                <Badge
                  variant={isReady ? "accent" : "outline"}
                  className="shrink-0 font-mono text-[10px]"
                >
                  {item.stageLabel}
                </Badge>
              </li>
            );
          })}
        </ul>

        <div className="space-y-2.5">
          <Separator />
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground">
            <span>Backend health probe</span>
            <code className="rounded border border-border bg-muted/50 px-1.5 py-0.5 font-mono text-[11px] text-foreground">
              GET /health
            </code>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
