import Link from "next/link";
import { ArrowUpRight, BookOpenText, Brain, GitBranch, Layers3, ShieldCheck, Sparkles } from "lucide-react";
import { TASK_STARTERS } from "@/services/task-starters";

export function WorkspaceIntro({ userId, projectId, canRun, canReadTasks, canApprove }: { userId: string; projectId: string; canRun: boolean; canReadTasks: boolean; canApprove: boolean }) {
  return <section className="workspace-intro" aria-label="工作空间使用指南">
    <div className="welcome-banner panel"><div><p className="eyebrow">YOUR AI WORKSPACE</p><h2>从这里开启研发协作</h2><p><strong>{userId}</strong>，你正在使用 <strong>{projectId}</strong>。选择一个目标，逐步建立属于这个项目的任务、知识和记忆。</p></div><div className="welcome-emblem" aria-hidden="true"><Layers3 size={36} /><span>WORKSPACE</span></div></div>
    {canRun ? <div className="starter-grid">{TASK_STARTERS.map((item, index) => <Link className="starter-card panel" key={item.id} href={`/workspace?${new URLSearchParams({ project: projectId, starter: item.id })}`}><span className="starter-icon">{index === 0 ? <GitBranch size={20} /> : index === 1 ? <BookOpenText size={20} /> : <ShieldCheck size={20} />}</span><h3>{item.title}</h3><p>{item.description}</p><span className="starter-link">准备分析 <ArrowUpRight size={14} /></span></Link>)}</div> : <div className="starter-grid compact">{canReadTasks && <Link className="starter-card panel" href={`/tasks?project=${encodeURIComponent(projectId)}`}><span className="starter-icon"><Layers3 size={20} /></span><h3>浏览我的任务</h3><p>查看授权范围内的任务、会话与历史结果。</p></Link>}{canApprove && <Link className="starter-card panel" href="/approvals"><span className="starter-icon"><ShieldCheck size={20} /></span><h3>核对待审批动作</h3><p>阅读固定提案与证据，在审批中心做出决定。</p></Link>}</div>}
    <div className="project-guidance panel"><div><Sparkles size={18} /><div><h3>让分析更贴近你的项目</h3><p>先整理资料与长期偏好，再通过任务逐步积累可追溯的结果。</p></div></div>{canReadTasks && <nav aria-label="项目资料入口"><Link href="/knowledge"><BookOpenText size={15} />整理知识库</Link><Link href="/memory"><Brain size={15} />管理项目记忆</Link></nav>}</div>
  </section>;
}
