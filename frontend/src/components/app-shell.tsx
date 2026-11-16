"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import {
  Activity,
  ArrowDownUp,
  BookOpenText,
  Bot,
  Boxes,
  CheckCheck,
  ChevronDown,
  Command,
  LayoutDashboard,
  Menu,
  PanelLeftClose,
  Settings2,
  ShieldCheck,
  Sparkles,
  X,
  LogOut,
} from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { ThemeToggle } from "./theme-toggle";

const sections = [
  {
    label: "工作空间",
    links: [
      { href: "/dashboard", label: "总览", icon: LayoutDashboard },
      { href: "/workspace", label: "Agent 工作台", icon: Bot },
      { href: "/tasks", label: "任务中心", icon: ArrowDownUp },
      { href: "/approvals", label: "审批中心", icon: ShieldCheck },
    ],
  },
  {
    label: "资源与系统",
    links: [
      { href: "/knowledge", label: "知识库", icon: BookOpenText },
      { href: "/memory", label: "记忆管理", icon: Boxes },
      { href: "/mcp", label: "MCP 工具", icon: Sparkles },
      { href: "/observability", label: "可观测性", icon: Activity },
    ],
  },
];

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname() ?? "";

  return (
    <nav aria-label="主导航" className="space-y-7 px-3 py-5">
      {sections.map((section) => (
        <div key={section.label}>
          <p className="px-3 pb-2 text-[11px] font-medium tracking-[0.08em] text-muted-foreground">
            {section.label}
          </p>
          <div className="space-y-1">
            {section.links.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || pathname.startsWith(`${href}/`);
              return (
                <Link
                  aria-current={active ? "page" : undefined}
                  className={`nav-link ${active ? "nav-link-active" : ""}`}
                  href={href}
                  key={href}
                  onClick={onNavigate}
                >
                  <Icon aria-hidden="true" size={16} strokeWidth={1.7} />
                  <span>{label}</span>
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const identity = useIdentity();
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const projectId = useWorkspaceStore((state) => state.projectId);
  const selectProject = useWorkspaceStore((state) => state.selectProject);
  const resetWorkspace = useWorkspaceStore((state) => state.reset);

  async function logout() {
    await fetch("/api/session", { method: "DELETE", credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(5000) }).catch(() => undefined);
    queryClient.clear();
    resetWorkspace();
    router.replace("/login");
  }

  if (pathname?.startsWith("/login")) return <>{children}</>;

  return (
    <div className="app-frame">
      <aside className="sidebar hidden lg:flex" aria-label="应用侧边栏">
        <div className="brand-row">
          <div className="brand-mark"><Command size={17} strokeWidth={2.2} /></div>
          <span className="brand-name">DevPilot</span>
          <PanelLeftClose className="ml-auto text-muted-foreground" size={16} />
        </div>
        <label className="workspace-switch" aria-label="切换授权项目">
          <span className="workspace-mark">DP</span>
          <select className="min-w-0 flex-1 bg-transparent text-xs font-medium outline-none" aria-label="授权项目" value={projectId ?? ""} onChange={(event) => {
            const next = event.target.value;
            selectProject(next);
            queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "identity" });
            if (pathname === "/workspace") router.replace(`/workspace?project=${encodeURIComponent(next)}`);
            if (pathname === "/tasks" || pathname === "/observability" || pathname === "/dashboard") {
              const query = new URLSearchParams(window.location.search);
              query.set("project", next);
              query.set("offset", "0");
              query.delete("task");
              window.history.pushState(null, "", `${pathname}?${query}`);
            }
          }}>
            {(identity.data?.projects ?? []).map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}
          </select>
          <ChevronDown size={14} />
        </label>
        <Navigation />
        <div className="sidebar-footer">
          <Link href="/settings" className="nav-link"><Settings2 size={16} />设置</Link>
          <div className="identity-row">
            <span className="avatar-mark">{identity.data?.user_id?.slice(0, 2).toUpperCase() ?? "DP"}</span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-xs font-medium">{identity.data?.user_id ?? "读取身份中"}</span>
              <span className="block text-[10px] text-muted-foreground">{projectId ?? "尚无授权项目"}</span>
            </span>
            <button type="button" className="icon-button" aria-label="退出登录" title="退出登录" onClick={() => void logout()}><LogOut size={15} /></button>
          </div>
        </div>
      </aside>

      {mobileOpen && (
        <div className="mobile-backdrop lg:hidden" role="presentation" onClick={() => setMobileOpen(false)}>
          <aside className="mobile-sidebar" aria-label="移动端导航" onClick={(event) => event.stopPropagation()}>
            <div className="brand-row">
              <div className="brand-mark"><Command size={17} /></div>
              <span className="brand-name">DevPilot</span>
              <button className="icon-button ml-auto" type="button" aria-label="关闭导航" onClick={() => setMobileOpen(false)}><X size={18} /></button>
            </div>
            <Navigation onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}

      <div className="main-column">
        <header className="topbar">
          <button className="icon-button lg:hidden" type="button" aria-label="打开导航" onClick={() => setMobileOpen(true)}><Menu size={19} /></button>
          <div className="breadcrumb"><span className="breadcrumb-muted">DevPilot</span><span className="breadcrumb-slash">/</span><span>研发协作平台</span></div>
          <div className="topbar-actions">
            <ThemeToggle />
            <span className="connection-state"><span className={`connection-dot ${identity.isError ? "connection-error" : ""}`} />{identity.isLoading ? "验证身份" : identity.isError ? "连接异常" : "已连接"}</span>
            {identity.data && <button type="button" className="login-link" onClick={() => void logout()}><span className="hidden sm:inline">退出</span><LogOut size={14} /></button>}
          </div>
        </header>
        <main className="main-content">{children}</main>
        <footer className="app-footer"><CheckCheck size={13} /> 数据按当前授权范围展示</footer>
      </div>
    </div>
  );
}
