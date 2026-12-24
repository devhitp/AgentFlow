import { cn } from "@/lib/utils";

interface BrandMarkProps {
  className?: string;
}

export function BrandMark({ className }: BrandMarkProps) {
  return (
    <div
      className={cn(
        "flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-border bg-primary text-primary-foreground",
        className
      )}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 20 20"
        fill="none"
        className="h-4 w-4"
        xmlns="http://www.w3.org/2000/svg"
      >
        <path
          d="M5.5 6.5L14.5 10L5.5 13.5"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="5" cy="6.5" r="2" fill="currentColor" />
        <circle cx="5" cy="13.5" r="2" fill="currentColor" />
        <circle cx="15" cy="10" r="2" fill="currentColor" />
      </svg>
    </div>
  );
}
