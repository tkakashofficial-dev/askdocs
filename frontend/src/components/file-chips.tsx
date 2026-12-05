"use client";

import { FileTextIcon, Loader2Icon, SheetIcon, TriangleAlertIcon, XIcon } from "lucide-react";
import { useState } from "react";

import type { Upload } from "@/components/use-uploads";
import type { DocumentInfo } from "@/lib/types";
import { cn } from "@/lib/utils";

const VISIBLE = 4;

function meta(document: DocumentInfo): string {
  if (document.status === "processing") return "Reading…";
  if (document.status === "failed") return "Failed";
  if (document.kind === "table") return `${document.row_count?.toLocaleString()} rows`;
  return `${document.page_count} ${document.page_count === 1 ? "page" : "pages"}`;
}

function KindIcon({ document }: { document: DocumentInfo }) {
  if (document.status === "processing") return <Loader2Icon className="size-3.5 animate-spin text-muted-foreground" />;
  if (document.status === "failed") return <TriangleAlertIcon className="size-3.5 text-destructive" />;
  return document.kind === "table" ? (
    <SheetIcon className="size-3.5 text-emerald-600 dark:text-emerald-400" />
  ) : (
    <FileTextIcon className="size-3.5 text-rose-500 dark:text-rose-400" />
  );
}

const chip = "group inline-flex h-8 max-w-full items-center gap-1.5 rounded-full border bg-background/70 pr-1 pl-2.5 text-xs";

interface Props {
  documents: DocumentInfo[];
  uploads: Upload[];
  onRemove: (document: DocumentInfo) => void;
}

/** The files in this session, as small pills inside the capsule. */
export function FileChips({ documents, uploads, onRemove }: Props) {
  const [showAll, setShowAll] = useState(false);
  const hidden = showAll ? 0 : Math.max(0, documents.length - VISIBLE);
  const shown = showAll ? documents : documents.slice(0, VISIBLE);

  return (
    <div className="flex flex-wrap gap-1.5">
      {uploads.map((upload) => (
        <span key={upload.key} className={cn(chip, "pr-2.5")}>
          <Loader2Icon className="size-3.5 animate-spin text-muted-foreground" />
          <span className="truncate font-medium">{upload.name}</span>
          <span className="text-muted-foreground tabular-nums">{upload.percent}%</span>
        </span>
      ))}
      {shown.map((document) => (
        <span
          key={document.id}
          className={cn(chip, document.status === "failed" && "border-destructive/30")}
          title={document.status === "failed" ? (document.error ?? "Failed") : document.filename}
        >
          <KindIcon document={document} />
          <span className="max-w-40 truncate font-medium">{document.filename}</span>
          <span className="text-muted-foreground">{meta(document)}</span>
          <button
            type="button"
            aria-label={`Remove ${document.filename}`}
            onClick={() => onRemove(document)}
            className="flex size-6 items-center justify-center rounded-full text-muted-foreground transition hover:bg-muted hover:text-foreground"
          >
            <XIcon className="size-3" />
          </button>
        </span>
      ))}
      {hidden > 0 && (
        <button type="button" onClick={() => setShowAll(true)} className={cn(chip, "px-3 text-muted-foreground hover:text-foreground")}>
          +{hidden} more
        </button>
      )}
    </div>
  );
}
