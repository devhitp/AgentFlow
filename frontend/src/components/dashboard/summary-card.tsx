import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { SummaryCardData } from "@/types/navigation";

interface SummaryCardProps {
  item: SummaryCardData;
}

export function SummaryCard({ item }: SummaryCardProps) {
  const Icon = item.icon;

  return (
    <Card className="flex flex-col justify-between">
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle className="text-xs font-medium text-muted-foreground">
          {item.title}
        </CardTitle>
        <div className="flex h-7 w-7 items-center justify-center rounded-md border border-border bg-muted/40 text-muted-foreground">
          <Icon className="h-3.5 w-3.5" aria-hidden="true" />
        </div>
      </CardHeader>
      <CardContent className="space-y-2.5">
        <div className="flex items-baseline justify-between gap-2">
          <span className="font-mono text-2xl font-semibold tracking-tight text-foreground">
            {item.value}
          </span>
          <Badge variant="outline" className="text-[11px]">
            {item.statusLabel}
          </Badge>
        </div>
        <p className="text-xs leading-relaxed text-muted-foreground">
          {item.description}
        </p>
      </CardContent>
    </Card>
  );
}
