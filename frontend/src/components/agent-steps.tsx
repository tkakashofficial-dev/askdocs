"use client";

import {
  BrainIcon,
  DatabaseIcon,
  GitBranchIcon,
  PenLineIcon,
  PlayIcon,
  SearchIcon,
  ShieldCheckIcon,
  SparklesIcon,
  type LucideIcon,
} from "lucide-react";
import { Fragment } from "react";

import type { AgentRun, TimedStep } from "@/lib/types";
import { cn } from "@/lib/utils";

// The agent's graph nodes, as named in the backend's "data-status" events (agent/graph.py).
const NODES: Record<string, { label: string; icon: LucideIcon }> = {
  routing: { label: "Route", icon: GitBranchIcon },
  planning: { label: "Plan", icon: BrainIcon }, // multi-step agent: the model picks the next tool
  rewriting: { label: "Rewrite", icon: PenLineIcon },
  searching: { label: "Search", icon: SearchIcon },
  answering: { label: "Write", icon: SparklesIcon },
  checking: { label: "Verify", icon: ShieldCheckIcon },
  sql: { label: "Write SQL", icon: DatabaseIcon },
  running_sql: { label: "Run SQL", icon: PlayIcon },
};

function node(step: TimedStep) {
  return NODES[step.step] ?? { label: step.step, icon: SparklesIcon };
}

function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

/** Live: the agent's path through its graph, drawn as it happens. Done nodes show their time. */
export function LiveTrace({ steps }: { steps: TimedStep[] }) {
  const current = steps.at(-1);
  return (
    <div className="space-y-3 py-1">
      <div className="flex items-start overflow-x-auto pb-1">
        {steps.length === 0 && <PendingNode />}
        {steps.map((step, index) => {
          const active = index === steps.length - 1;
          const { label, icon: Icon } = node(step);
          const next = steps[index + 1];
          return (
            <Fragment key={`${step.step}-${index}`}>
              {index > 0 && <span className="connector-done mt-4 h-0.5 w-6 shrink-0 rounded-full sm:w-10" />}
              <div className="flex w-16 shrink-0 animate-in flex-col items-center gap-1.5 duration-300 fade-in zoom-in-90">
                <span
                  className={cn(
                    "relative flex size-8 items-center justify-center rounded-full",
                    active
                      ? "bg-brand text-brand-foreground shadow-lg shadow-primary/30"
                      : "bg-primary/10 text-primary ring-1 ring-primary/25",
                  )}
                >
                  {active && <span className="absolute inset-0 animate-ping rounded-full bg-primary/30" />}
                  <Icon className="relative size-4" />
                </span>
                <span className={cn("text-xs font-medium", !active && "text-muted-foreground")}>{label}</span>
                <span className="text-[11px] text-muted-foreground tabular-nums">
                  {next ? seconds(next.at - step.at) : "…"}
                </span>
              </div>
            </Fragment>
          );
        })}
      </div>
      <p className="text-shimmer text-sm font-medium">{current?.label ?? "Thinking..."}</p>
    </div>
  );
}

function PendingNode() {
  return (
    <div className="flex w-16 shrink-0 flex-col items-center gap-1.5">
      <span className="relative flex size-8 items-center justify-center rounded-full bg-brand text-brand-foreground">
        <span className="absolute inset-0 animate-ping rounded-full bg-primary/30" />
        <SparklesIcon className="relative size-4" />
      </span>
      <span className="text-xs font-medium">Start</span>
    </div>
  );
}

/** After the answer: the same path in one quiet line, with the time of every step. */
export function TraceSummary({ run }: { run: AgentRun }) {
  if (run.steps.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-1 text-[11px] text-muted-foreground" title="Agent steps, timed in your browser">
      {run.steps.map((step, index) => {
        const { label, icon: Icon } = node(step);
        const end = run.steps[index + 1]?.at ?? run.endedAt;
        return (
          <Fragment key={`${step.step}-${index}`}>
            {index > 0 && <span className="h-px w-3 bg-border" />}
            <span className="inline-flex items-center gap-1 rounded-full border bg-card px-2 py-0.5">
              <Icon className="size-3 text-primary" />
              {label}
              <span className="tabular-nums opacity-70">{seconds(end - step.at)}</span>
            </span>
          </Fragment>
        );
      })}
      <span className="ml-1.5 font-medium tabular-nums">{seconds(run.endedAt - run.startedAt)} total</span>
    </div>
  );
}
