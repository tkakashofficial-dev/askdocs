"use client";

import { FileUpIcon } from "lucide-react";
import { useEffect, useState } from "react";

/** Drop files anywhere on the page: a full-screen hint appears while dragging. */
export function DropOverlay({ onFiles }: { onFiles: (files: FileList) => void }) {
  const [active, setActive] = useState(false);

  useEffect(() => {
    let depth = 0; // dragenter/dragleave fire for every child element, so count them
    const hasFiles = (e: DragEvent) => e.dataTransfer?.types.includes("Files") ?? false;
    const onEnter = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth += 1;
      setActive(true);
    };
    const onOver = (e: DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const onLeave = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setActive(false);
    };
    const onDrop = (e: DragEvent) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      depth = 0;
      setActive(false);
      if (e.dataTransfer?.files.length) onFiles(e.dataTransfer.files);
    };
    window.addEventListener("dragenter", onEnter);
    window.addEventListener("dragover", onOver);
    window.addEventListener("dragleave", onLeave);
    window.addEventListener("drop", onDrop);
    return () => {
      window.removeEventListener("dragenter", onEnter);
      window.removeEventListener("dragover", onOver);
      window.removeEventListener("dragleave", onLeave);
      window.removeEventListener("drop", onDrop);
    };
  }, [onFiles]);

  if (!active) return null;
  return (
    <div className="pointer-events-none fixed inset-0 z-50 flex animate-in items-center justify-center bg-background/75 p-6 backdrop-blur-md duration-200 fade-in">
      <div className="flex w-full max-w-md flex-col items-center rounded-[32px] border-2 border-dashed border-foreground/20 bg-card/60 px-8 py-14 text-center">
        <div className="ai-glow-static flex size-14 items-center justify-center rounded-full text-white shadow-lg">
          <FileUpIcon className="size-6" />
        </div>
        <p className="mt-5 font-serif text-3xl">Drop to add your files</p>
        <p className="mt-1.5 text-sm text-muted-foreground">PDF, CSV or Excel · up to 10 MB each</p>
      </div>
    </div>
  );
}
