"use client";

import { useSyncExternalStore } from "react";
import { Moon, Sun, UserRound, FolderKanban, ShieldCheck } from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import { currentTheme, serverTheme, setTheme, subscribeTheme } from "@/lib/theme";
import { resourceError } from "@/hooks/use-resource-boundary";

const roles: Record<string, string> = { developer: "研发成员", viewer: "只读成员", approver: "审批人" };
export function SettingsView() {
  const identity = useIdentity();
  const theme = useSyncExternalStore(subscribeTheme, currentTheme, serverTheme);
  return <div className="page-stack settings-page"><div><p className="eyebrow">YOUR PREFERENCES</p><h1 className="page-title">工作空间设置</h1><p className="page-description">调整显示方式，了解当前账户与可访问项目。</p></div>
    <section className="panel settings-section"><div className="settings-heading"><Sun size={20} /><div><h2>外观</h2><p>选择舒适的显示方式。此设备会记住你的偏好。</p></div></div><div className="theme-options" role="group" aria-label="外观主题"><button type="button" aria-pressed={theme === "light"} onClick={() => setTheme("light")}><Sun size={22} /><span>浅色主题</span><small>明亮、清晰，适合日间使用</small></button><button type="button" aria-pressed={theme === "dark"} onClick={() => setTheme("dark")}><Moon size={22} /><span>深色主题</span><small>柔和暗色，适合低光环境</small></button></div></section>
    <section className="panel settings-section"><div className="settings-heading"><UserRound size={20} /><div><h2>账户与项目</h2><p>项目成员与角色由管理员维护。</p></div></div>{identity.isPending ? <p className="resource-hint">正在读取账户…</p> : identity.isError ? <p role="alert">{resourceError(identity.error)}</p> : <><div className="settings-account"><span>当前账户</span><strong>{identity.data.user_id}</strong></div><div className="settings-projects">{identity.data.projects.map((project) => <article key={project.project_id}><FolderKanban size={19} /><div><h3>{project.project_id}</h3><p>{project.roles.map((role) => roles[role] ?? role).join(" · ") || "未分配角色"}</p></div></article>)}</div></>}</section>
    <section className="panel settings-section"><div className="settings-heading"><ShieldCheck size={20} /><div><h2>协作与访问</h2><p>使用你自己的访问令牌登录，分析、记忆与任务历史按当前授权范围展示。需要调整访问项目时，请联系管理员。</p></div></div><p className="resource-hint">Agent 分析默认只读。涉及外部写入的提案需要单独核对和审批，申请人与审批人应使用不同身份。</p></section>
  </div>;
}
