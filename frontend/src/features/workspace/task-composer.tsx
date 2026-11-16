"use client";

import { Play, Square } from "lucide-react";
import { useState } from "react";
import { starterPrompt, TASK_STARTERS } from "@/services/task-starters";

export function TaskComposer({ busy, enabled, onSubmit, onStop, initialStarter }: { busy: boolean; enabled: boolean; onSubmit: (text: string) => void; onStop: () => void; initialStarter?: string | null }) {
  const [message, setMessage] = useState(() => starterPrompt(initialStarter));
  return <form className="composer" onSubmit={(event) => { event.preventDefault(); if (!busy && enabled && message.trim()) { onSubmit(message.trim()); setMessage(""); } }}>
    <div className="composer-presets" role="group" aria-label="任务示例">{TASK_STARTERS.map((item) => <button key={item.id} type="button" aria-label={`填入${item.title}`} disabled={busy || !enabled} onClick={() => setMessage((current) => `${current.trim() ? current + "\n\n" : ""}${item.prompt}`.slice(0, 8000))}>{item.title}</button>)}</div>
    <textarea aria-label="研发任务内容" className="composer-input" maxLength={8000} placeholder={enabled ? "描述研发问题，或继续本会话…" : "当前项目无任务运行权限"} value={message} onChange={(event) => setMessage(event.target.value)} disabled={busy || !enabled} />
    <div className="composer-bottom"><span>真实后端执行 · 中断连接后可补读</span><button className={`button ${busy ? "button-stop" : "button-primary"}`} type={busy ? "button" : "submit"} onClick={busy ? onStop : undefined} disabled={!enabled || !busy && !message.trim()}>{busy ? <><Square size={13} />中断连接</> : <><Play size={14} />提交任务</>}</button></div>
  </form>;
}
