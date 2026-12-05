"use client";

import { CheckIcon, ChevronDownIcon } from "lucide-react";
import { useState } from "react";

import type { StatusUpdate } from "@/lib/types";
import { cn } from "@/lib/utils";

const clean = (label: string) => label.replace(/(\.{3}|…)$/, "");

/** While the agent works: one calm line with the current step (not a list of everything). */
export function LiveStatus({ steps }: { steps: StatusUpdate[] }) {
  const current = steps.at(-1);
  const label = current ? clean(current.label) : "Thinking";
  return (
    <div className="flex items-center gap-2.5 py-1 text-sm">
      <span className="relative flex size-2.5">
        <span className="ai-glow absolute inset-0 animate-ping rounded-full opacity-60" />
        <span className="ai-glow relative size-2.5 rounded-full" />
      </span>
      <span key={label} className="text-shimmer animate-in font-medium duration-300 fade-in slide-in-from-bottom-1">
        {label}
      </span>
    </div>
  );
}

/** After the answer: "4 steps · 2.5 s", which opens the full list. */
export function StepsToggle({ steps, ms }: { steps: StatusUpdate[]; ms: number }) {
  const [open, setOpen] = useState(false);
  if (steps.length === 0) return null;
  return (
    <div className="contents">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-xs text-muted-foreground transition hover:bg-muted hover:text-foreground"
      >
        {steps.length} {steps.length === 1 ? "step" : "steps"} · {(ms / 1000).toFixed(1)} s
        <ChevronDownIcon className={cn("size-3 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <ol className="basis-full space-y-1.5 pt-1 pl-1">
          {steps.map((step, index) => (
            <li key={`${step.step}-${index}`} className="flex items-center gap-2 text-xs text-muted-foreground">
              <CheckIcon className="size-3" /> {clean(step.label)}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
