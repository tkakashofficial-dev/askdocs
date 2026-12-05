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
  /** Set by the UI when opening the page: the answer sentences that cite this source. */
  focus?: string;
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

/** Where a cited passage sits on its page: boxes are [x0, y0, x1, y1] fractions of the page size. */
export interface Highlights {
  page: number;
  page_count: number;
  boxes: [number, number, number, number][];
}

/** A status event plus when it arrived (browser clock, ms). */
export interface TimedStep extends StatusUpdate {
  at: number;
}

/** What the agent did for one answer, measured in the browser. */
export interface AgentRun {
  steps: TimedStep[];
  startedAt: number;
  endedAt: number;
}
