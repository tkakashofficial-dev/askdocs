import type { DocumentInfo, Highlights } from "./types";
import { getSessionId } from "./session";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

function sessionHeaders(): Record<string, string> {
  return { "X-Session-ID": getSessionId() };
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    // not JSON
  }
  return `Request failed (${response.status})`;
}

export async function listDocuments(): Promise<DocumentInfo[]> {
  const response = await fetch(`${API_URL}/api/documents`, { headers: sessionHeaders() });
  if (!response.ok) throw new Error(await errorMessage(response));
  return (await response.json()) as DocumentInfo[];
}

export async function deleteDocument(id: string): Promise<void> {
  const response = await fetch(`${API_URL}/api/documents/${id}`, {
    method: "DELETE",
    headers: sessionHeaders(),
  });
  if (!response.ok) throw new Error(await errorMessage(response));
}

// fetch() cannot report upload progress, so uploads use XMLHttpRequest.
export function uploadDocument(file: File, onProgress: (percent: number) => void): Promise<DocumentInfo> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/api/documents`);
    for (const [name, value] of Object.entries(sessionHeaders())) xhr.setRequestHeader(name, value);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // ignore
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body as DocumentInfo);
      } else {
        const detail = (body as { detail?: unknown } | null)?.detail;
        reject(new Error(typeof detail === "string" ? detail : `Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error("Could not reach the server."));
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

/** Add the sample files (UAE Labour Law PDF, fictional handbook PDF + leave CSV) to this session. */
export async function loadSampleFiles(): Promise<DocumentInfo[]> {
  const response = await fetch(`${API_URL}/api/demo`, { method: "POST", headers: sessionHeaders() });
  if (!response.ok) throw new Error(await errorMessage(response));
  return (await response.json()) as DocumentInfo[];
}

/**
 * One PDF page as an image. An <img> tag cannot send the session header, so the image is
 * fetched here and shown through a temporary object URL (revoke it when done).
 */
export async function fetchPageImage(documentId: string, page: number): Promise<string> {
  const response = await fetch(`${API_URL}/api/documents/${documentId}/pages/${page}`, {
    headers: sessionHeaders(),
  });
  if (!response.ok) throw new Error(await errorMessage(response));
  return URL.createObjectURL(await response.blob());
}

export async function fetchHighlights(documentId: string, chunkId: string, focus?: string): Promise<Highlights> {
  const params = new URLSearchParams({ chunk_id: chunkId });
  if (focus) params.set("focus", focus);
  const url = `${API_URL}/api/documents/${documentId}/highlights?${params}`;
  const response = await fetch(url, { headers: sessionHeaders() });
  if (!response.ok) throw new Error(await errorMessage(response));
  return (await response.json()) as Highlights;
}

export type LiveStats = {
  questions: number;
  questionsToday: number;
  dailyCap: number;
  latencyP50Ms: number | null;
  latencyP95Ms: number | null;
  firstTokenP50Ms: number | null;
  tokensPerQuestion: number | null;
  refused: number;
  errors: number;
  groundingFlagged: number;
  routes: Record<string, number>;
  perDay: { day: string; questions: number }[];
};

export async function getStats(): Promise<LiveStats> {
  const response = await fetch(`${API_URL}/api/stats`);
  if (!response.ok) throw new Error(await errorMessage(response));
  return (await response.json()) as LiveStats;
}
