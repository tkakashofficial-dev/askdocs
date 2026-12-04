"use client";

import { FileTextIcon } from "lucide-react";
import { Fragment } from "react";

import type { AskDocsMessage, CitationCheck, Source } from "@/lib/types";

interface Props {
  message: AskDocsMessage;
  onOpenSource: (source: Source) => void;
}

const CITATION = /(\[\d{1,3}\])/g;

export function Answer({ message, onOpenSource }: Props) {
  let text = "";
  let sources: Source[] = [];
  let citations: CitationCheck | null = null;
  for (const part of message.parts) {
    if (part.type === "text") text += part.text;
    else if (part.type === "data-sources") sources = part.data.sources;
    else if (part.type === "data-citations") citations = part.data;
  }
  const byId = new Map(sources.map((s) => [s.id, s]));
  const cited = citations && !citations.refused ? citations.cited.map((id) => byId.get(id)).filter((s) => s !== undefined) : [];

  return (
    <div className="space-y-3">
      <p className="whitespace-pre-wrap leading-relaxed">
        {text.split(CITATION).map((piece, i) => {
          const match = /^\[(\d{1,3})\]$/.exec(piece);
          if (!match) return <Fragment key={i}>{piece}</Fragment>;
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
    </div>
  );
}
