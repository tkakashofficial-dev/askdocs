import { FileSearchIcon } from "lucide-react";

import { cn } from "@/lib/utils";

export function LogoMark({ className }: { className?: string }) {
  return (
    <div
      className={cn(
        "bg-brand flex size-8 shrink-0 items-center justify-center rounded-[10px] text-brand-foreground shadow-md shadow-primary/25 ring-1 ring-white/20",
        className,
      )}
    >
      <FileSearchIcon className="size-[55%]" strokeWidth={2.2} />
    </div>
  );
}

export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <LogoMark />
      <div className="leading-tight">
        <p className="text-[15px] font-semibold tracking-tight">AskDocs</p>
        <p className="text-[11px] text-muted-foreground">Answers with sources</p>
      </div>
    </div>
  );
}
