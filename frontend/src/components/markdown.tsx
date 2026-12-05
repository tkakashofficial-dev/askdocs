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
            className="mx-0.5 inline-flex h-[18px] min-w-[18px] -translate-y-px items-center justify-center rounded-md bg-primary/12 px-1 align-middle text-[11px] font-semibold text-primary ring-1 ring-primary/20 transition hover:bg-primary hover:text-primary-foreground"
          >
            {source.id}
          </button>
        );
      }
      return (
        <a href={href} target="_blank" rel="noreferrer noopener" className="font-medium text-primary underline underline-offset-4">
          {children}
        </a>
      );
    },
    p: ({ children }) => <p className="leading-7 [&:not(:first-child)]:mt-3">{children}</p>,
    ul: ({ children }) => <ul className="my-3 ml-5 list-disc space-y-1.5 marker:text-primary/60">{children}</ul>,
    ol: ({ children }) => <ol className="my-3 ml-5 list-decimal space-y-1.5 marker:text-muted-foreground">{children}</ol>,
    li: ({ children }) => <li className="pl-1 leading-7">{children}</li>,
    strong: ({ children }) => <strong className="font-semibold text-foreground">{children}</strong>,
    h1: ({ children }) => <h3 className="mt-4 mb-2 text-base font-semibold">{children}</h3>,
    h2: ({ children }) => <h3 className="mt-4 mb-2 text-base font-semibold">{children}</h3>,
    h3: ({ children }) => <h4 className="mt-3 mb-1.5 font-semibold">{children}</h4>,
    code: ({ children }) => <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[0.85em]">{children}</code>,
    pre: ({ children }) => <pre className="my-3 overflow-x-auto rounded-lg bg-muted p-3 text-sm">{children}</pre>,
    blockquote: ({ children }) => (
      <blockquote className="my-3 border-l-2 border-primary/40 pl-3 text-muted-foreground">{children}</blockquote>
    ),
    table: ({ children }) => (
      <div className="my-3 overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">{children}</table>
      </div>
    ),
    th: ({ children }) => <th className="border-b bg-muted/60 px-3 py-2 text-left font-medium">{children}</th>,
    td: ({ children }) => <td className="border-b px-3 py-2 last:border-0">{children}</td>,
  };

  return (
    <div className="text-[15px] text-foreground/90">
      <Markdown remarkPlugins={[remarkGfm]} components={components}>
        {markdown}
      </Markdown>
    </div>
  );
}
