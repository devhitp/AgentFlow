import { Badge } from "@/components/ui/badge";

interface OverviewHeaderProps {
  title: string;
  description: string;
  statusLabel: string;
}

export function OverviewHeader({
  title,
  description,
  statusLabel,
}: OverviewHeaderProps) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
          {title}
        </h1>
        <p className="max-w-2xl text-sm text-muted-foreground">{description}</p>
      </div>
      <Badge variant="neutral" className="w-fit font-mono text-[11px]">
        {statusLabel}
      </Badge>
    </div>
  );
}
