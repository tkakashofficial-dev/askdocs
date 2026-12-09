"use client";

import {
  ArrowUpRightIcon,
  CheckIcon,
  CopyIcon,
  SearchIcon,
  SearchXIcon,
  ShieldAlertIcon,
  ShieldCheckIcon,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { AnswerMarkdown } from "@/components/markdown";
import { SqlResultView } from "@/components/sql-result";
import type { AskDocsMessage, CitationCheck, GroundingVerdict, Source, SqlResult } from "@/lib/types";
import { citingSentences, plainText } from "@/lib/text";
import { cn } from "@/lib/utils";

interface Props {
  message: AskDocsMessage;
  streaming: boolean;
  activeChunkId?: string | null;
  onOpenSource: (source: Source) => void;
}

function readParts(message: AskDocsMessage) {
  let text = "";
  let sources: Source[] = [];
  let citations: CitationCheck | null = null;
  let grounding: GroundingVerdict | null = null;
  let rewrite: string | null = null;
  // The multi-step agent can run more than one query for one answer: show each of them.
  const queries: SqlResult[] = [];
  for (const part of message.parts) {
    if (part.type === "text") text += part.text;
    else if (part.type === "data-sources") sources = part.data.sources;
    else if (part.type === "data-citations") citations = part.data;
    else if (part.type === "data-grounding") grounding = part.data;
    else if (part.type === "data-rewrite") rewrite = part.data.query;
    else if (part.type === "data-sql") queries.push(part.data);
  }
  return { text, sources, citations, grounding, rewrite, queries };
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      aria-label="Copy answer"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(
          () => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          },
          () => toast.error("Could not copy"),
        );
      }}
      className="inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-muted-foreground transition hover:bg-muted hover:text-foreground"
    >
      {copied ? <CheckIcon className="size-3.5 text-emerald-600" /> : <CopyIcon className="size-3.5" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

export function Answer({ message, streaming, activeChunkId, onOpenSource }: Props) {
  const { text, sources, citations, grounding, rewrite, queries } = readParts(message);
  const byId = new Map(sources.map((s) => [s.id, s]));
  // Opening a source also sends the sentences that cite it, so the page highlight is precise.
  const open = (source: Source) => onOpenSource({ ...source, focus: citingSentences(text, source.id) });
  const cited =
    citations && !citations.refused
      ? citations.cited.map((id) => byId.get(id)).filter((s) => s !== undefined)
      : [];

  if (citations?.refused) {
    return (
      <div className="flex items-start gap-3 rounded-xl border border-dashed bg-muted/30 p-4">
        <SearchXIcon className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
        <div>
          <p className="font-medium">{text}</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Try different words, or upload the document that covers this topic.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {rewrite && (
        <p className="inline-flex items-center gap-1.5 rounded-full border bg-card px-2.5 py-1 text-xs text-muted-foreground">
          <SearchIcon className="size-3" /> Searched for “{rewrite}”
        </p>
      )}

      {queries.map((query, index) => (
        <SqlResultView key={index} result={query} />
      ))}

      {text && (
        <div className={streaming ? "streaming-caret" : undefined}>
          <AnswerMarkdown text={text} sources={byId} onOpenSource={open} />
        </div>
      )}

      {cited.length > 0 && (
        <div>
          <p className="mb-2 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Sources</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {cited.map((source) => (
              <button
                key={source.id}
                type="button"
                onClick={() => open(source)}
                className={cn(
                  "group rounded-2xl border bg-card p-3 text-left shadow-(--glass-shadow) backdrop-blur-xl transition hover:-translate-y-0.5 hover:border-primary/40",
                  activeChunkId === source.chunkId && "border-primary/50 ring-2 ring-primary/20",
                )}
              >
                <div className="flex items-center gap-2">
                  <span className="flex size-5 shrink-0 items-center justify-center rounded-md bg-primary/10 text-[11px] font-semibold text-primary ring-1 ring-primary/20 group-hover:bg-primary group-hover:text-primary-foreground">
                    {source.id}
                  </span>
                  <span className="truncate text-xs font-medium">{source.filename}</span>
                  <span className="ml-auto shrink-0 rounded bg-muted px-1.5 py-px text-[11px] text-muted-foreground">
                    p. {source.page}
                  </span>
                </div>
                <p className="mt-2 line-clamp-2 text-xs leading-5 text-muted-foreground">{plainText(source.content)}</p>
                <p className="mt-2 flex items-center gap-1 text-[11px] font-medium text-primary opacity-70 transition group-hover:opacity-100">
                  View highlighted page <ArrowUpRightIcon className="size-3" />
                </p>
              </button>
            ))}
          </div>
        </div>
      )}

      {grounding && !grounding.supported && (
        <div className="rounded-xl border border-amber-500/30 bg-amber-500/8 p-3 text-xs text-amber-800 dark:text-amber-300">
          <p className="flex items-center gap-1.5 font-medium">
            <ShieldAlertIcon className="size-3.5" /> Some parts may not be supported by your files:
          </p>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-5">
            {grounding.unsupportedClaims.map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </div>
      )}

      {!streaming && text && (
        <div className="flex flex-wrap items-center gap-2">
          {grounding?.supported && (
            <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-700 ring-1 ring-emerald-500/20 dark:text-emerald-400">
              <ShieldCheckIcon className="size-3.5" /> Verified against sources
            </span>
          )}
          <CopyButton text={text} />
        </div>
      )}
    </div>
  );
}
