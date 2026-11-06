import { CapabilityNotice } from "@/components/capability-notice";

const unavailable = {
  knowledge: { title: "知识文件管理 API 尚未接入", detail: "后端会从受信任的数据目录执行真实索引与检索，尚未提供文档上传、删除、索引状态或检索测试 HTTP API。" },
  observability: { title: "聚合观测 API 尚未接入", detail: "任务详情包含真实持久化事件。当前后端尚未提供按时间范围聚合的 Trace、Token、延迟、MCP 成功率或指标接口。" },
  settings: { title: "系统设置由服务端管理", detail: "模型凭据、MCP 凭据和项目注册属于服务端配置。前端不会展示或修改未提供业务 API 的密钥配置。" },
} as const;

export function CapabilityPage({ capability }: { capability: keyof typeof unavailable }) {
  const names = { knowledge: "知识库", observability: "可观测性", settings: "系统设置" };
  const notice = unavailable[capability];
  return <div className="page-stack"><div><p className="eyebrow">DEV WORKSPACE</p><h1 className="page-title">{names[capability]}</h1><p className="page-description">仅呈现已接入的真实后端能力</p></div><CapabilityNotice title={notice.title} detail={notice.detail} /></div>;
}
