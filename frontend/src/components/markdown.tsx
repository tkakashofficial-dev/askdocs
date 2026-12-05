"use client";

import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import type { Source } from "@/lib/types";

interface Props {
  text: string;
  sources: Map<number, Source>;
  onOpenSource: (source: Source) => void;
}

// "[1]" in the answer becomes a link "#cite-1", which the `a` renderer turns into a citation pill.
const CITATION = /\[(\d{1,3})\](?!\()/g;

export function AnswerMarkdown({ text, sources, onOpenSource }: Props) {
  const markdown = sources.size > 0 ? text.replace(CITATION, "[$1](#cite-$1)") : text;

  const components: Components = {
    a({ href, children }) {
      const match = href?.match(/^#cite-(\d+)$/);
      if (match) {
        const source = sources.get(Number(match[1]));
        if (!source) {
          // The model cited a number that matches no retrieved source: show it, but not as a link.
          return (
            <span className="text-xs text-muted-foreground line-through" title="This citation matches no source">
              [{match[1]}]
            </span>
          );
        }
        return (
          <button
            type="button"
            onClick={() => onOpenSource(source)}
            title={`${source.filename} · page ${source.page}`}
            className="mx-0.5 inline-flex size-[18px] -translate-y-0.5 items-center justify-center rounded-full bg-muted align-middle text-[10px] font-semibold text-foreground/70 ring-1 ring-border transition hover:bg-foreground hover:text-background hover:ring-foreground"
          >
            {source.id}
          </button>
        );
      }
      return (
        <a href={href} target="_blank" rel="noreferrer noopener" className="underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground">
          {children}
        </a>
      );
    },
    p: ({ children }) => <p className="[&:not(:first-child)]:mt-4">{children}</p>,
    ul: ({ children }) => <ul className="my-4 ml-5 list-disc space-y-2 marker:text-muted-foreground">{children}</ul>,
    ol: ({ children }) => <ol className="my-4 ml-5 list-decimal space-y-2 marker:text-muted-foreground">{children}</ol>,
    li: ({ children }) => <li className="pl-1.5">{children}</li>,
    strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
    h1: ({ children }) => <h3 className="mt-6 mb-2 text-lg font-semibold tracking-tight">{children}</h3>,
    h2: ({ children }) => <h3 className="mt-6 mb-2 text-lg font-semibold tracking-tight">{children}</h3>,
    h3: ({ children }) => <h4 className="mt-5 mb-1.5 font-semibold">{children}</h4>,
    code: ({ children }) => <code className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[0.85em]">{children}</code>,
    pre: ({ children }) => <pre className="my-4 overflow-x-auto rounded-2xl bg-muted p-4 text-sm">{children}</pre>,
    blockquote: ({ children }) => (
      <blockquote className="my-4 border-l-2 border-foreground/20 pl-4 text-muted-foreground">{children}</blockquote>
    ),
    table: ({ children }) => (
      <div className="my-4 overflow-x-auto rounded-2xl border">
        <table className="w-full text-sm">{children}</table>
      </div>
    ),
    th: ({ children }) => <th className="border-b bg-muted/50 px-3 py-2 text-left font-medium">{children}</th>,
    td: ({ children }) => <td className="border-b px-3 py-2">{children}</td>,
  };

  return (
    <div className="text-[15.5px] leading-[1.75] text-foreground/90">
      <Markdown remarkPlugins={[remarkGfm]} components={components}>
        {markdown}
      </Markdown>
    </div>
  );
}
