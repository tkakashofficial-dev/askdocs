"use client";

import { FileTextIcon, Loader2Icon, SheetIcon, Trash2Icon, UploadIcon } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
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
  onChanged: () => void;
}

export function DocumentsPanel({ documents, loadError, onChanged }: Props) {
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
    <div className="flex h-full flex-col gap-4 p-4">
      <div>
        <h2 className="text-sm font-semibold">Your files</h2>
        <p className="text-xs text-muted-foreground">PDF, CSV or Excel, up to 10 MB. Deleted after 24 hours.</p>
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
          "flex cursor-pointer flex-col items-center gap-2 rounded-lg border border-dashed p-5 text-center text-sm transition-colors hover:bg-muted/50",
          dragging && "border-primary bg-muted",
        )}
      >
        <UploadIcon className="size-5 text-muted-foreground" />
        <span>
          <span className="font-medium">Click to upload</span> or drag files here
        </span>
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

      {uploads.map((upload) => (
        <div key={upload.key} className="space-y-1">
          <p className="truncate text-xs">Uploading {upload.name}</p>
          <Progress value={upload.percent} />
        </div>
      ))}

      {loadError && <p className="text-xs text-destructive">{loadError}</p>}

      <ul className="flex flex-col gap-2 overflow-y-auto">
        {documents.map((document) => (
          <li key={document.id} className="flex items-start gap-2 rounded-lg border p-2">
            {document.kind === "table" ? (
              <SheetIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            ) : (
              <FileTextIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            )}
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm" title={document.filename}>
                {document.filename}
              </p>
              {document.status === "processing" && (
                <Badge variant="secondary" className="mt-1">
                  <Loader2Icon className="animate-spin" /> Processing
                </Badge>
              )}
              {document.status === "ready" && (
                <Badge variant="outline" className="mt-1">
                  {document.kind === "table"
                    ? `Table ${document.table_name} · ${document.row_count?.toLocaleString()} rows`
                    : `Ready · ${document.page_count} ${document.page_count === 1 ? "page" : "pages"}`}
                </Badge>
              )}
              {document.status === "failed" && (
                <>
                  <Badge variant="destructive" className="mt-1">
                    Failed
                  </Badge>
                  <p className="mt-1 text-xs text-destructive">{document.error}</p>
                </>
              )}
            </div>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`Delete ${document.filename}`}
              onClick={() => void handleDelete(document)}
            >
              <Trash2Icon />
            </Button>
          </li>
        ))}
        {documents.length === 0 && uploads.length === 0 && (
          <li className="text-xs text-muted-foreground">No files yet.</li>
        )}
      </ul>
    </div>
  );
}
