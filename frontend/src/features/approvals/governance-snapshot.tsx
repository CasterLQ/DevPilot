"use client";

import type { GovernanceAction } from "@/types/m5-governance";
import { safeGovernanceIssueUrl } from "@/services/m5-governance";

export function GovernanceSnapshot({ action }: { action: GovernanceAction }) {
  const issueUrl = safeGovernanceIssueUrl(action);
  return (
    <div className="proposal-snapshot">
      <div className="proposal-state">
        <span className="status-tag status-pending">{action.state}</span>
        <span>
          审批 {action.approval.decision} · v{action.approval.version}
        </span>
        <span>操作 {action.operation.state}</span>
      </div>
      <h3>固定审批快照</h3>
      <dl className="proposal-facts">
        <dt>仓库</dt>
        <dd>{action.payload.repository}</dd>
        <dt>标题</dt>
        <dd>{action.payload.title}</dd>
        <dt>风险说明</dt>
        <dd>{action.payload.risk}</dd>
        <dt>到期时间</dt>
        <dd>{new Date(action.expires_at).toLocaleString("zh-CN")}</dd>
        <dt>配置版本</dt>
        <dd>{action.config_version}</dd>
        <dt>派发次数</dt>
        <dd>{action.operation.dispatch_count}</dd>
        <dt>内容 Hash</dt>
        <dd>
          <code>{action.content_hash}</code>
        </dd>
        <dt>来源报告 Hash</dt>
        <dd>
          <code>{action.source_report_hash}</code>
        </dd>
        <dt>来源任务</dt>
        <dd>
          <code>{action.source_task_id}</code>
        </dd>
        <dt>请求人</dt>
        <dd>{action.requester_id}</dd>
      </dl>
      <section>
        <h4>完整正文</h4>
        <pre className="proposal-body" tabIndex={0}>
          {action.payload.body}
        </pre>
      </section>
      <section>
        <h4>证据来源</h4>
        <ul className="proposal-evidence">
          {action.payload.evidence.map((ref) => (
            <li key={ref}>
              <code>{ref}</code>
            </li>
          ))}
        </ul>
      </section>
      {action.reason_code && <p role="status">{action.reason_code}</p>}
      {action.late_cancel && (
        <p className="workspace-alert">
          取消请求已记录，远端 Issue 仍以核对结果为准。
        </p>
      )}
      {action.operation.error_code && (
        <p role="alert">{action.operation.error_code}</p>
      )}
      {issueUrl && (
        <p>
          <a
            className="text-link"
            href={issueUrl}
            target="_blank"
            rel="noreferrer"
          >
            查看已核对 Issue #{action.operation.issue_number}
          </a>
        </p>
      )}
    </div>
  );
}
