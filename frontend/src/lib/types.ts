import type { UIMessage } from "ai";

export type DocumentStatus = "processing" | "ready" | "failed";

export interface DocumentInfo {
  id: string;
  filename: string;
  status: DocumentStatus;
  page_count: number | null;
  error: string | null;
  created_at: string;
}

export interface Source {
  id: number; // the number used in citations, e.g. [1]
  chunkId: string;
  documentId: string;
  filename: string;
  page: number;
  content: string;
}

export interface CitationCheck {
  cited: number[];
  invalid: number[];
  refused: boolean;
}

export interface StatusUpdate {
  step: string;
  label: string;
}

// Custom "data-*" parts the backend streams, typed for useChat.
export type AskDocsDataParts = {
  sources: { sources: Source[] };
  citations: CitationCheck;
  status: StatusUpdate;
};

export type AskDocsMessage = UIMessage<never, AskDocsDataParts>;
