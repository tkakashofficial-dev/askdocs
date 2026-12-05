"use client";

import {
  CheckIcon,
  ChevronDownIcon,
  DatabaseIcon,
  GitBranchIcon,
  Loader2Icon,
  PenLineIcon,
  PlayIcon,
  SearchIcon,
  ShieldCheckIcon,
  SparklesIcon,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";

import type { StatusUpdate } from "@/lib/types";
import { cn } from "@/lib/utils";

// The agent's steps, as sent by the backend in "data-status" events (see agent/graph.py).
const ICONS: Record<string, LucideIcon> = {
  routing: GitBranchIcon,
  rewriting: PenLineIcon,
  searching: SearchIcon,
  answering: SparklesIcon,
  checking: ShieldCheckIcon,
  sql: DatabaseIcon,
  running_sql: PlayIcon,
};

function label(step: StatusUpdate): string {
  return step.label.replace(/\.{3}$|…$/, "");
}

/** Live progress while the agent works: done steps get a tick, the current one shimmers. */
export function LiveSteps({ steps }: { steps: StatusUpdate[] }) {
  const items = steps.length > 0 ? steps : [{ step: "thinking", label: "Thinking" }];
  return (
    <ol className="space-y-2 py-1">
      {items.map((step, index) => {
        const active = index === items.length - 1;
        const Icon = ICONS[step.step] ?? SparklesIcon;
        return (
          <li
            key={`${step.step}-${index}`}
            className="flex animate-in items-center gap-2.5 text-sm duration-300 fade-in slide-in-from-bottom-1"
          >
            <span
              className={cn(
                "flex size-6 items-center justify-center rounded-full ring-1",
                active ? "bg-primary/10 text-primary ring-primary/25" : "bg-muted text-muted-foreground ring-border",
              )}
            >
              {active ? <Loader2Icon className="size-3.5 animate-spin" /> : <CheckIcon className="size-3.5" />}
            </span>
            <Icon className={cn("size-3.5", active ? "text-primary" : "text-muted-foreground/70")} />
            <span className={active ? "text-shimmer font-medium" : "text-muted-foreground"}>{label(step)}</span>
          </li>
        );
      })}
    </ol>
  );
}

/** After the answer: a quiet "N steps · 2.4 s" line that expands into the full list. */
export function StepsSummary({ steps, ms }: { steps: StatusUpdate[]; ms: number }) {
  const [open, setOpen] = useState(false);
  if (steps.length === 0) return null;
  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 -ml-2 text-xs text-muted-foreground transition hover:bg-muted hover:text-foreground"
      >
        <SparklesIcon className="size-3 text-primary" />
        {steps.length} {steps.length === 1 ? "step" : "steps"} · {(ms / 1000).toFixed(1)} s
        <ChevronDownIcon className={cn("size-3 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <ol className="mt-2 ml-1 space-y-1.5 border-l pl-4">
          {steps.map((step, index) => {
            const Icon = ICONS[step.step] ?? SparklesIcon;
            return (
              <li key={`${step.step}-${index}`} className="flex items-center gap-2 text-xs text-muted-foreground">
                <Icon className="size-3" /> {label(step)}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
