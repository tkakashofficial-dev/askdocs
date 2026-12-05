import type { UIMessage } from "ai";

export type DocumentStatus = "processing" | "ready" | "failed";

export interface DocumentInfo {
  id: string;
  filename: string;
  kind: "pdf" | "table";
  status: DocumentStatus;
  page_count: number | null;
  table_name: string | null;
  row_count: number | null;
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

export interface GroundingVerdict {
  supported: boolean;
  unsupportedClaims: string[];
}

export interface SqlResult {
  sql: string;
  columns?: string[];
  rows?: unknown[][];
  truncated?: boolean;
  error?: string;
}

export interface StatusUpdate {
  step: string;
  label: string;
}

// Custom "data-*" parts the backend streams, typed for useChat.
export type AskDocsDataParts = {
  sources: { sources: Source[] };
  citations: CitationCheck;
  grounding: GroundingVerdict;
  rewrite: { query: string };
  sql: SqlResult;
  status: StatusUpdate;
};

export type AskDocsMessage = UIMessage<never, AskDocsDataParts>;

/** What the agent did for one answer, measured in the browser (steps + total time). */
export interface AgentRun {
  steps: StatusUpdate[];
  ms: number;
}
