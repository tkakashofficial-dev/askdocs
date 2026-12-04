"use client";

import { useCallback, useEffect, useState } from "react";

import { listDocuments } from "@/lib/api";
import type { DocumentInfo } from "@/lib/types";

const POLL_MS = 1500;

/** Loads this session's documents and polls while any of them is still processing. */
export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setDocuments(await listDocuments());
      setLoadError(null);
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "Could not load documents.");
    }
  }, []);

  useEffect(() => {
    // Initial load (async, so the state update happens after the effect, not during it).
    const timer = setTimeout(refresh, 0);
    return () => clearTimeout(timer);
  }, [refresh]);

  const processing = documents.some((d) => d.status === "processing");
  useEffect(() => {
    if (!processing) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [processing, refresh]);

  return { documents, loadError, refresh };
}
