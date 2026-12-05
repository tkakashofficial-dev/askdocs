"use client";

import { CheckIcon, CopyIcon, FileTextIcon, SearchXIcon, ShieldAlertIcon } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { AnswerMarkdown } from "@/components/markdown";
import { SqlResultView } from "@/components/sql-result";
import { StepsToggle } from "@/components/status-line";
import type { AgentRun, AskDocsMessage, CitationCheck, GroundingVerdict, Source, SqlResult } from "@/lib/types";

interface Props {
  message: AskDocsMessage;
  streaming: boolean;
  run?: AgentRun;
  onOpenSource: (source: Source) => void;
}

function readParts(message: AskDocsMessage) {
  let text = "";
  let sources: Source[] = [];
  let citations: CitationCheck | null = null;
  let grounding: GroundingVerdict | null = null;
  let rewrite: string | null = null;
  let sql: SqlResult | null = null;
  for (const part of message.parts) {
    if (part.type === "text") text += part.text;
    else if (part.type === "data-sources") sources = part.data.sources;
    else if (part.type === "data-citations") citations = part.data;
    else if (part.type === "data-grounding") grounding = part.data;
    else if (part.type === "data-rewrite") rewrite = part.data.query;
    else if (part.type === "data-sql") sql = part.data;
  }
  return { text, sources, citations, grounding, rewrite, sql };
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      aria-label="Copy answer"
      title="Copy"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(
          () => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          },
          () => toast.error("Could not copy"),
        );
      }}
      className="flex size-7 items-center justify-center rounded-full text-muted-foreground transition hover:bg-muted hover:text-foreground"
    >
      {copied ? <CheckIcon className="size-3.5" /> : <CopyIcon className="size-3.5" />}
    </button>
  );
}

export function Answer({ message, streaming, run, onOpenSource }: Props) {
  const { text, sources, citations, grounding, rewrite, sql } = readParts(message);
  const byId = new Map(sources.map((s) => [s.id, s]));
  const cited =
    citations && !citations.refused
      ? citations.cited.map((id) => byId.get(id)).filter((s) => s !== undefined)
      : [];

  if (citations?.refused) {
    return (
      <div className="flex items-start gap-3.5">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-muted">
          <SearchXIcon className="size-4 text-muted-foreground" />
        </span>
        <div className="pt-1">
          <p className="font-medium">{text}</p>
          <p className="mt-1 text-sm text-muted-foreground">Try other words, or add the file that covers this topic.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {rewrite && <p className="text-xs text-muted-foreground">Searched for “{rewrite}”</p>}

      {sql && <SqlResultView result={sql} />}

      {text && (
        <div className={streaming ? "streaming-caret" : undefined}>
          <AnswerMarkdown text={text} sources={byId} onOpenSource={onOpenSource} />
        </div>
      )}

      {cited.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {cited.map((source) => (
            <button
              key={source.id}
              type="button"
              onClick={() => onOpenSource(source)}
              title="See the exact passage"
              className="inline-flex h-8 max-w-full items-center gap-2 rounded-full border bg-card pr-3 pl-1 text-xs transition hover:border-foreground/25 hover:shadow-sm"
            >
              <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-[10px] font-semibold">
                {source.id}
              </span>
              <FileTextIcon className="size-3.5 shrink-0 text-muted-foreground" />
              <span className="max-w-48 truncate font-medium">{source.filename}</span>
              <span className="shrink-0 text-muted-foreground">p. {source.page}</span>
            </button>
          ))}
        </div>
      )}

      {grounding && !grounding.supported && (
        <div className="rounded-2xl bg-amber-500/10 p-4 text-sm text-amber-900 dark:text-amber-200">
          <p className="flex items-center gap-2 font-medium">
            <ShieldAlertIcon className="size-4" /> Some parts may not be supported by your files
          </p>
          <ul className="mt-2 list-disc space-y-1 pl-6 text-[13px]">
            {grounding.unsupportedClaims.map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </div>
      )}

      {!streaming && text && (
        <div className="-ml-1 flex flex-wrap items-center gap-1">
          {grounding?.supported && (
            <span className="inline-flex h-7 items-center gap-1.5 rounded-full px-2 text-xs text-emerald-700 dark:text-emerald-400">
              <span className="size-1.5 rounded-full bg-emerald-500" /> Checked against your files
            </span>
          )}
          <CopyButton text={text} />
          {run && <StepsToggle steps={run.steps} ms={run.ms} />}
        </div>
      )}
    </div>
  );
}
