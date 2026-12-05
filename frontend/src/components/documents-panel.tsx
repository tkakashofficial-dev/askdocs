"use client";

import {
  CloudUploadIcon,
  FileTextIcon,
  FlaskConicalIcon,
  Loader2Icon,
  SheetIcon,
  ShieldIcon,
  Trash2Icon,
  TriangleAlertIcon,
} from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { deleteDocument, uploadDocument } from "@/lib/api";
import type { DocumentInfo } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Upload {
  key: string;
  name: string;
  percent: number;
}

interface Props {
  documents: DocumentInfo[];
  loadError: string | null;
  loadingSamples: boolean;
  onChanged: () => void;
  onLoadSamples: () => void;
}

function FileTile({ kind }: { kind: DocumentInfo["kind"] }) {
  return kind === "table" ? (
    <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 ring-1 ring-emerald-500/20 dark:text-emerald-400">
      <SheetIcon className="size-4" />
    </div>
  ) : (
    <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-rose-500/10 text-rose-600 ring-1 ring-rose-500/20 dark:text-rose-400">
      <FileTextIcon className="size-4" />
    </div>
  );
}

function describe(document: DocumentInfo): string {
  if (document.kind === "table") return `${document.row_count?.toLocaleString()} rows · table ${document.table_name}`;
  return `${document.page_count} ${document.page_count === 1 ? "page" : "pages"} · PDF`;
}

export function DocumentsPanel({ documents, loadError, loadingSamples, onChanged, onLoadSamples }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [dragging, setDragging] = useState(false);

  async function handleFiles(files: FileList | File[]) {
    for (const file of Array.from(files)) {
      const key = `${file.name}-${crypto.randomUUID()}`;
      setUploads((current) => [...current, { key, name: file.name, percent: 0 }]);
      try {
        await uploadDocument(file, (percent) =>
          setUploads((current) => current.map((u) => (u.key === key ? { ...u, percent } : u))),
        );
        onChanged();
      } catch (error) {
        toast.error(`${file.name}: ${error instanceof Error ? error.message : "Upload failed"}`);
      } finally {
        setUploads((current) => current.filter((u) => u.key !== key));
      }
    }
  }

  async function handleDelete(document: DocumentInfo) {
    try {
      await deleteDocument(document.id);
      onChanged();
      toast.success(`Removed ${document.filename}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Delete failed");
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files.length) void handleFiles(event.dataTransfer.files);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center justify-between px-1 pb-2">
        <h2 className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">Knowledge base</h2>
        {documents.length > 0 && (
          <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium text-muted-foreground">
            {documents.length}
          </span>
        )}
      </div>

      <div
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "group flex cursor-pointer flex-col items-center gap-2 rounded-xl border border-dashed border-border bg-background/60 px-4 py-5 text-center transition-all hover:border-primary/50 hover:bg-accent/40",
          dragging && "scale-[1.01] border-primary bg-accent/60",
        )}
      >
        <div className="flex size-10 items-center justify-center rounded-full bg-primary/10 text-primary ring-1 ring-primary/15 transition group-hover:scale-105">
          <CloudUploadIcon className="size-5" />
        </div>
        <div>
          <p className="text-sm font-medium">Drop files or click to upload</p>
          <p className="mt-0.5 text-xs text-muted-foreground">PDF, CSV or Excel · up to 10 MB</p>
        </div>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.csv,.xlsx"
          multiple
          className="hidden"
          onChange={(e) => {
            if (e.target.files?.length) void handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      <div className="mt-3 min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-1">
        {uploads.map((upload) => (
          <div key={upload.key} className="rounded-xl border bg-card p-3 shadow-xs">
            <div className="mb-2 flex items-center gap-2 text-sm">
              <Loader2Icon className="size-3.5 animate-spin text-primary" />
              <span className="truncate">{upload.name}</span>
              <span className="ml-auto text-xs text-muted-foreground tabular-nums">{upload.percent}%</span>
            </div>
            <Progress value={upload.percent} />
          </div>
        ))}

        {loadError && (
          <p className="flex items-center gap-1.5 rounded-lg bg-destructive/10 px-3 py-2 text-xs text-destructive">
            <TriangleAlertIcon className="size-3.5" /> {loadError}
          </p>
        )}

        {documents.map((document) => (
          <div
            key={document.id}
            className="group relative flex items-center gap-3 rounded-xl border border-transparent p-2 transition hover:border-border hover:bg-card hover:shadow-xs"
          >
            <FileTile kind={document.kind} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium" title={document.filename}>
                {document.filename}
              </p>
              {document.status === "ready" && <p className="truncate text-xs text-muted-foreground">{describe(document)}</p>}
              {document.status === "processing" && (
                <div className="mt-1.5 space-y-1">
                  <p className="text-xs text-muted-foreground">Reading and indexing…</p>
                  <div className="progress-indeterminate h-1 rounded-full bg-muted" />
                </div>
              )}
              {document.status === "failed" && (
                <p className="text-xs text-destructive" title={document.error ?? undefined}>
                  {document.error ?? "Failed"}
                </p>
              )}
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`Delete ${document.filename}`}
              onClick={() => void handleDelete(document)}
              className="text-muted-foreground opacity-0 transition group-hover:opacity-100 hover:text-destructive focus-visible:opacity-100 max-md:opacity-100"
            >
              <Trash2Icon />
            </Button>
          </div>
        ))}

        {documents.length === 0 && uploads.length === 0 && (
          <div className="space-y-3 px-1 pt-2">
            <p className="text-xs leading-5 text-muted-foreground">
              Your files appear here. Each browser has its own private space.
            </p>
            <button
              type="button"
              disabled={loadingSamples}
              onClick={onLoadSamples}
              className="flex w-full items-center gap-3 rounded-xl border border-primary/20 bg-primary/5 p-3 text-left transition hover:border-primary/40 hover:bg-primary/10 disabled:opacity-60"
            >
              <span className="bg-brand flex size-8 shrink-0 items-center justify-center rounded-lg text-white">
                {loadingSamples ? <Loader2Icon className="size-4 animate-spin" /> : <FlaskConicalIcon className="size-4" />}
              </span>
              <span>
                <span className="block text-sm font-medium">Try sample files</span>
                <span className="block text-xs text-muted-foreground">Handbook PDF + leave spreadsheet</span>
              </span>
            </button>
          </div>
        )}
      </div>

      <div className="mt-3 flex gap-2 rounded-xl border bg-card/60 p-3 text-[11px] leading-4 text-muted-foreground">
        <ShieldIcon className="mt-px size-3.5 shrink-0 text-primary" />
        <p>
          Files are deleted after 24 hours. Don&apos;t upload private documents: free AI services may use the data.
        </p>
      </div>
    </div>
  );
}
