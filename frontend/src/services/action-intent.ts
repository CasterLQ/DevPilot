import { z } from "zod";

export type ProposalScope = { userId: string; projectId: string; sourceTaskId: string };
const prefix = "devpilot:proposal-intent:";
const IntentSchema = z.object({
  version: z.literal(1), userId: z.string().min(1), projectId: z.string().min(1), sourceTaskId: z.string().min(1),
  intentKey: z.string().uuid(), submitted: z.boolean(), actionId: z.string().min(1).optional(),
});
export type ProposalIntent = z.infer<typeof IntentSchema> & { persisted: boolean };
const pendingIntents = new Map<string, ProposalIntent>();

function storageKey(scope: ProposalScope) {
  return prefix + [scope.userId, scope.projectId, scope.sourceTaskId].map(encodeURIComponent).join(":");
}

function saveIntent(record: z.infer<typeof IntentSchema>): ProposalIntent {
  let persisted = false;
  const key = storageKey(record);
  try { sessionStorage.setItem(key, JSON.stringify(record)); persisted = true; } catch { /* The current page keeps the same intent. */ }
  const saved = { ...record, persisted };
  pendingIntents.set(key, saved);
  return saved;
}

export function getProposalIntent(scope: ProposalScope): ProposalIntent | null {
  const key = storageKey(scope);
  const pending = pendingIntents.get(key);
  if (pending) return pending;
  let raw: string | null;
  try { raw = sessionStorage.getItem(key); } catch { return null; }
  if (raw === null) return null;
  try {
    const record = IntentSchema.parse(JSON.parse(raw));
    if (record.userId !== scope.userId || record.projectId !== scope.projectId || record.sourceTaskId !== scope.sourceTaskId) throw new Error("scope");
    const saved = { ...record, persisted: true };
    pendingIntents.set(key, saved);
    return saved;
  } catch { throw new Error("提案恢复记录不可用，请先到审批中心核对已有提案"); }
}

export function getOrCreateProposalIntent(scope: ProposalScope): string {
  const record = getProposalIntent(scope);
  if (record) return record.intentKey;
  return saveIntent({ ...scope, version: 1, intentKey: crypto.randomUUID(), submitted: false }).intentKey;
}

export function markProposalSubmitted(scope: ProposalScope) {
  const record = getProposalIntent(scope);
  if (!record) throw new Error("提案意图尚未建立");
  return saveIntent({ ...IntentSchema.parse(record), submitted: true });
}

export function rememberProposalAction(scope: ProposalScope, actionId: string) {
  const record = getProposalIntent(scope);
  if (!record) throw new Error("提案意图尚未建立");
  return saveIntent({ ...IntentSchema.parse(record), submitted: true, actionId });
}

export function clearProposalIntents(userId?: string) {
  const scopePrefix = userId === undefined ? prefix : `${prefix}${encodeURIComponent(userId)}:`;
  for (const key of pendingIntents.keys()) if (key.startsWith(scopePrefix)) pendingIntents.delete(key);
  try {
    const keys = Array.from({ length: sessionStorage.length }, (_, index) => sessionStorage.key(index));
    for (const key of keys) if (key?.startsWith(scopePrefix)) sessionStorage.removeItem(key);
  } catch { /* Storage access can be disabled by the browser. */ }
}
