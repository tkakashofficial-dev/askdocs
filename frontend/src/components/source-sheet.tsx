"use client";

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
            <SheetHeader className="px-6 pt-8 pb-5">
              <SheetDescription className="flex items-center gap-2 text-xs">
                <span className="flex size-5 items-center justify-center rounded-full bg-foreground text-[10px] font-semibold text-background">
                  {source.id}
                </span>
                Source · page {source.page}
              </SheetDescription>
              <SheetTitle className="font-serif text-3xl leading-tight font-normal tracking-tight break-words">
                {source.filename}
              </SheetTitle>
            </SheetHeader>
            <div className="flex-1 overflow-y-auto px-6 pb-8">
              <p className="mb-3 text-xs text-muted-foreground">The exact passage the answer used:</p>
              <blockquote className="rounded-2xl bg-muted/60 p-5 text-[15px] leading-7 whitespace-pre-wrap">
                {source.content}
              </blockquote>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
