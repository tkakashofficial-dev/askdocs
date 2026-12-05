"use client";

import { useState } from "react";
import { toast } from "sonner";

import { deleteDocument, uploadDocument } from "@/lib/api";
import type { DocumentInfo } from "@/lib/types";

export interface Upload {
  key: string;
  name: string;
  percent: number;
}

const ACCEPTED = /\.(pdf|csv|xlsx)$/i;

/** Uploads files one by one with progress, and deletes documents. Calls onChanged after each change. */
export function useUploads(onChanged: () => void) {
  const [uploads, setUploads] = useState<Upload[]>([]);

  async function upload(files: FileList | File[]) {
    for (const file of Array.from(files)) {
      if (!ACCEPTED.test(file.name)) {
        toast.error(`${file.name}: only PDF, CSV or Excel (.xlsx) files`);
        continue;
      }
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

  async function remove(document: DocumentInfo) {
    try {
      await deleteDocument(document.id);
      onChanged();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Delete failed");
    }
  }

  return { uploads, upload, remove };
}
