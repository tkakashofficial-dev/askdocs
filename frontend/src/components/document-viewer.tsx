"use client";

import { ChevronLeftIcon, ChevronRightIcon, FileTextIcon, HighlighterIcon, QuoteIcon, XIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { fetchHighlights, fetchPageImage } from "@/lib/api";
import type { Highlights, Source } from "@/lib/types";
import { plainText } from "@/lib/text";
import { cn } from "@/lib/utils";

interface Props {
  source: Source;
  onClose: () => void;
}

type Loaded<T> = T | "error" | undefined; // undefined = still loading

/**
 * The real PDF page next to the answer, with the cited passage highlighted like a marker pen.
 * The parent gives this component a new `key` per citation, so its state starts fresh each time.
 */
export function DocumentViewer({ source, onClose }: Props) {
  const [page, setPage] = useState(source.page);
  const [images, setImages] = useState<Record<number, Loaded<string>>>({});
  const [highlights, setHighlights] = useState<Loaded<Highlights>>(undefined);
  const [loadedPage, setLoadedPage] = useState<number | null>(null);
  const requested = useRef(new Set<number>());
  const objectUrls = useRef<string[]>([]);
  const firstBox = useRef<HTMLSpanElement>(null);

  // Where the passage is on its page (asked once per citation).
  useEffect(() => {
    let cancelled = false;
    fetchHighlights(source.documentId, source.chunkId, source.focus).then(
      (result) => !cancelled && setHighlights(result),
      () => !cancelled && setHighlights("error"),
    );
    return () => {
      cancelled = true;
    };
  }, [source.documentId, source.chunkId, source.focus]);

  // The page image (each page fetched once, kept while the viewer is open).
  useEffect(() => {
    if (requested.current.has(page)) return;
    requested.current.add(page);
    fetchPageImage(source.documentId, page).then(
      (url) => {
        objectUrls.current.push(url);
        setImages((current) => ({ ...current, [page]: url }));
      },
      () => setImages((current) => ({ ...current, [page]: "error" })),
    );
  }, [source.documentId, page]);

  useEffect(() => {
    const urls = objectUrls.current;
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, []);

  const boxes = highlights && highlights !== "error" && highlights.page === page ? highlights.boxes : [];
  const pageCount = highlights && highlights !== "error" ? highlights.page_count : null;
  const image = images[page];
  const onCitedPage = page === source.page;

  // Once the page image and the boxes are both there, bring the first highlight into view.
  useEffect(() => {
    if (loadedPage === page && boxes.length > 0) {
      firstBox.current?.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }, [loadedPage, page, boxes.length]);

  return (
    <div className="flex h-full min-h-0 flex-col bg-background">
      <header className="flex items-center gap-3 border-b px-4 py-3">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-rose-500/10 text-rose-600 ring-1 ring-rose-500/20 dark:text-rose-400">
          <FileTextIcon className="size-4" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold" title={source.filename}>
            {source.filename}
          </p>
          <p className="flex items-center gap-1.5 text-xs whitespace-nowrap text-muted-foreground">
            Page {page}
            {pageCount ? ` of ${pageCount}` : ""}
            {onCitedPage && (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-400/15 px-1.5 py-px text-[11px] font-medium text-amber-700 dark:text-amber-300">
                <HighlighterIcon className="size-3" /> <span className="max-sm:hidden">Source</span> {source.id}
              </span>
            )}
          </p>
        </div>
        <div className="flex items-center rounded-lg border bg-card p-0.5 shadow-xs">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Previous page"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            <ChevronLeftIcon />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Next page"
            disabled={pageCount !== null && page >= pageCount}
            onClick={() => setPage((p) => p + 1)}
          >
            <ChevronRightIcon />
          </Button>
        </div>
        <Button variant="ghost" size="icon-sm" aria-label="Close" onClick={onClose}>
          <XIcon />
        </Button>
      </header>

      <div className="relative flex-1 overflow-auto bg-muted/50 p-3 sm:p-6">
        {image === "error" ? (
          <div className="mx-auto max-w-xl rounded-xl border bg-card p-5 text-sm shadow-xs">
            <p className="font-medium">Page preview isn&apos;t available for this file.</p>
            <p className="mt-1 text-muted-foreground">
              Files uploaded before previews were added only keep their text. Here is the exact passage:
            </p>
            <blockquote className="mt-4 rounded-lg border-l-2 border-amber-400 bg-amber-400/10 p-3 leading-relaxed whitespace-pre-wrap">
              {plainText(source.content)}
            </blockquote>
          </div>
        ) : (
          <div
            key={page}
            className="relative mx-auto w-full max-w-[720px] animate-in overflow-hidden rounded-md bg-white shadow-2xl ring-1 shadow-black/15 ring-black/5 duration-300 fade-in zoom-in-[0.98]"
          >
            {image ? (
              // eslint-disable-next-line @next/next/no-img-element -- a local object URL, not an optimisable asset
              <img
                src={image}
                alt={`Page ${page} of ${source.filename}`}
                className="block w-full select-none"
                draggable={false}
                onLoad={() => setLoadedPage(page)}
              />
            ) : (
              <div className="aspect-[1/1.414] w-full animate-pulse bg-gradient-to-b from-zinc-100 to-zinc-50" />
            )}
            {image &&
              loadedPage === page &&
              boxes.map(([x0, y0, x1, y1], index) => (
                <span
                  key={index}
                  ref={index === 0 ? firstBox : undefined}
                  className="highlight-box absolute rounded-[3px]"
                  style={{
                    left: `${x0 * 100 - 0.4}%`,
                    top: `${y0 * 100 - 0.15}%`,
                    width: `${(x1 - x0) * 100 + 0.8}%`,
                    height: `${(y1 - y0) * 100 + 0.3}%`,
                    animationDelay: `${150 + index * 90}ms`,
                  }}
                />
              ))}
          </div>
        )}

        {!onCitedPage && image !== "error" && (
          <button
            type="button"
            onClick={() => setPage(source.page)}
            className="sticky bottom-2 left-1/2 mt-4 flex -translate-x-1/2 items-center gap-1.5 rounded-full bg-foreground px-3.5 py-2 text-xs font-medium text-background shadow-lg transition hover:opacity-90"
          >
            <HighlighterIcon className="size-3.5" /> Back to the cited page {source.page}
          </button>
        )}
      </div>

      <details className="group border-t bg-card/60 px-4 py-3">
        <summary className="flex cursor-pointer list-none items-center gap-2 text-xs font-medium text-muted-foreground [&::-webkit-details-marker]:hidden">
          <QuoteIcon className="size-3.5 text-primary" /> Passage used in the answer
          <ChevronRightIcon className={cn("ml-auto size-3.5 transition-transform group-open:rotate-90")} />
        </summary>
        <p className="mt-2 max-h-40 overflow-y-auto text-sm leading-relaxed whitespace-pre-wrap text-foreground/85">
          {plainText(source.content)}
        </p>
      </details>
    </div>
  );
}
