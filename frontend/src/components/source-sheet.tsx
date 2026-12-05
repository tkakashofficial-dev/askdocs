"use client";

import { FileTextIcon, QuoteIcon } from "lucide-react";

import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Source } from "@/lib/types";

interface Props {
  source: Source | null;
  onClose: () => void;
}

export function SourceSheet({ source, onClose }: Props) {
  return (
    <Sheet open={source !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="w-full gap-0 sm:max-w-lg">
        {source && (
          <>
            <SheetHeader className="border-b pb-4">
              <div className="flex items-center gap-3 pr-8">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-rose-500/10 text-rose-600 ring-1 ring-rose-500/20 dark:text-rose-400">
                  <FileTextIcon className="size-5" />
                </div>
                <div className="min-w-0">
                  <SheetTitle className="truncate text-base" title={source.filename}>
                    {source.filename}
                  </SheetTitle>
                  <SheetDescription className="mt-0.5 flex items-center gap-2">
                    <span className="rounded-md bg-primary/10 px-1.5 py-px text-[11px] font-semibold text-primary">
                      Source {source.id}
                    </span>
                    <span>Page {source.page}</span>
                  </SheetDescription>
                </div>
              </div>
            </SheetHeader>
            <div className="flex-1 overflow-y-auto p-4">
              <p className="mb-3 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                <QuoteIcon className="size-3.5 text-primary" /> The exact passage the answer used
              </p>
              <blockquote className="rounded-xl border-l-2 border-primary bg-muted/40 p-4 text-sm leading-7 whitespace-pre-wrap">
                {source.content}
              </blockquote>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
