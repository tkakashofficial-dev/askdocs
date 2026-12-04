"use client";

import { FileTextIcon } from "lucide-react";

import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import type { Source } from "@/lib/types";

interface Props {
  source: Source | null;
  onClose: () => void;
}

export function SourceSheet({ source, onClose }: Props) {
  return (
    <Sheet open={source !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-lg">
        {source && (
          <>
            <SheetHeader>
              <SheetTitle className="flex items-center gap-2">
                <FileTextIcon className="size-4" /> Source [{source.id}]
              </SheetTitle>
              <SheetDescription>
                {source.filename} · page {source.page}
              </SheetDescription>
            </SheetHeader>
            <div className="overflow-y-auto px-4 pb-6">
              <p className="mb-2 text-xs text-muted-foreground">
                The exact passage the answer was based on:
              </p>
              <blockquote className="whitespace-pre-wrap rounded-lg border bg-muted/40 p-3 text-sm leading-relaxed">
                {source.content}
              </blockquote>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
