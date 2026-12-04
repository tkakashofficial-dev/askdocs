// Each browser gets a random id. The backend only shows documents uploaded with the same id,
// so users never see each other's files (like a tenant id).
const KEY = "askdocs-session-id";

export function getSessionId(): string {
  let id = window.localStorage.getItem(KEY);
  if (!id) {
    id = crypto.randomUUID();
    window.localStorage.setItem(KEY, id);
  }
  return id;
}

export function resetSessionId(): string {
  window.localStorage.removeItem(KEY);
  return getSessionId();
}
