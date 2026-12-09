export type TaskIntent = { key: string; project_id: string; message: string; session_id?: string };
const prefix = "devpilot:task-intent:";

export function taskIntentKey(tenantId: string, userId: string, projectId: string) {
  return prefix + JSON.stringify([tenantId, userId, projectId]);
}
export function readTaskIntent(key: string): TaskIntent | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (value && typeof value.key === "string" && typeof value.project_id === "string" && typeof value.message === "string" && (value.session_id === undefined || typeof value.session_id === "string")) return value;
  } catch { /* Storage can be unavailable in private browsing. */ }
  return null;
}
export function saveTaskIntent(key: string, value: TaskIntent | null) {
  try {
    if (value) sessionStorage.setItem(key, JSON.stringify(value));
    else sessionStorage.removeItem(key);
  } catch { /* The active page still retains its in-memory request. */ }
}
export function clearTaskIntents() {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(prefix)) sessionStorage.removeItem(key);
  } catch { /* No persistent browser state is available. */ }
}
