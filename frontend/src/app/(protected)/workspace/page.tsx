import { WorkspaceView } from "@/features/workspace/workspace-view";
import { Suspense } from "react";

export default function WorkspacePage() {
  return <Suspense fallback={<div className="workspace-state">加载工作台…</div>}><WorkspaceView /></Suspense>;
}
