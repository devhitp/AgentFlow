import { Activity } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export function RecentActivityPanel() {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0 pb-4">
        <div className="space-y-1">
          <CardTitle>Recent Activity</CardTitle>
          <CardDescription>
            Execution events, agent updates, and workflow runs will be listed here.
          </CardDescription>
        </div>
        <Badge variant="outline" className="shrink-0 text-[11px]">
          Empty
        </Badge>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col">
        <div className="flex flex-1 flex-col items-center justify-center rounded-md border border-dashed border-border bg-muted/25 px-6 py-12 text-center">
          <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-md border border-border bg-background text-muted-foreground">
            <Activity className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="text-sm font-medium text-foreground">
            No execution activity yet
          </p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
            Agent registration and workflow execution are scheduled for later
            sprints. This feed remains empty until real run events are emitted.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
