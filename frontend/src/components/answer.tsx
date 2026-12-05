"use client";

import { FileTextIcon, SearchIcon, ShieldAlertIcon, ShieldCheckIcon } from "lucide-react";
import { Fragment } from "react";

import { SqlResultView } from "@/components/sql-result";
import type { AskDocsMessage, CitationCheck, GroundingVerdict, Source, SqlResult } from "@/lib/types";

interface Props {
  message: AskDocsMessage;
  onOpenSource: (source: Source) => void;
}

const CITATION = /(\[\d{1,3}\])/g;

export function Answer({ message, onOpenSource }: Props) {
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
  const byId = new Map(sources.map((s) => [s.id, s]));
  const cited =
    citations && !citations.refused
      ? citations.cited.map((id) => byId.get(id)).filter((s) => s !== undefined)
      : [];

  return (
    <div className="space-y-3">
      {rewrite && (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <SearchIcon className="size-3" /> Searched for: “{rewrite}”
        </p>
      )}

      {sql && <SqlResultView result={sql} />}

      <p className="whitespace-pre-wrap leading-relaxed">
        {text.split(CITATION).map((piece, i) => {
          const match = /^\[(\d{1,3})\]$/.exec(piece);
          if (!match || sources.length === 0) return <Fragment key={i}>{piece}</Fragment>;
          const source = byId.get(Number(match[1]));
          if (!source) {
            // The model cited a number that matches no retrieved source: show it, but not as a link.
            return (
              <span key={i} className="text-muted-foreground line-through" title="This citation matches no source">
                {piece}
              </span>
            );
          }
          return (
            <button
              key={i}
              type="button"
              onClick={() => onOpenSource(source)}
              title={`${source.filename}, page ${source.page}`}
              className="mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded-md bg-primary/10 px-1 align-baseline text-xs font-medium text-primary hover:bg-primary/20"
            >
              {source.id}
            </button>
          );
        })}
      </p>

      {cited.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {cited.map((source) => (
            <button
              key={source.id}
              type="button"
              onClick={() => onOpenSource(source)}
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs hover:bg-muted"
            >
              <FileTextIcon className="size-3" />
              <span className="font-medium">[{source.id}]</span>
              <span className="max-w-48 truncate">{source.filename}</span>
              <span className="text-muted-foreground">p. {source.page}</span>
            </button>
          ))}
        </div>
      )}

      {grounding?.supported && (
        <p className="flex items-center gap-1.5 text-xs text-emerald-700 dark:text-emerald-400">
          <ShieldCheckIcon className="size-3.5" /> Checked: every claim is supported by the sources.
        </p>
      )}
      {grounding && !grounding.supported && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-2 text-xs text-amber-800 dark:text-amber-300">
          <p className="flex items-center gap-1.5 font-medium">
            <ShieldAlertIcon className="size-3.5" /> Some parts may not be supported by your files:
          </p>
          <ul className="mt-1 list-disc pl-5">
            {grounding.unsupportedClaims.map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
