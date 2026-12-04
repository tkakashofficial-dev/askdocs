import type { DocumentInfo } from "./types";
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
