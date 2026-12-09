import { ArrowRight, Command, KeyRound, ShieldCheck } from "lucide-react";
import { ThemeToggle } from "@/components/theme-toggle";

const loginErrors: Record<string, string> = {
  origin: "登录请求来源无效，请刷新页面后重试。",
  request: "登录请求格式无效。",
  token: "请输入访问令牌。",
  credentials: "访问令牌无效，或账号没有可访问的项目。",
  backend: "暂时无法连接 DevPilot 后端，请稍后重试。",
  rate: "登录请求过于频繁，请稍后重试。",
};

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const params = await searchParams;
  const demoToken = process.env.DEVPILOT_PUBLIC_DEMO_TOKEN?.trim();
  return (
    <main className="login-page">
      <div className="login-theme"><ThemeToggle /></div>
      <section className="login-introduction" aria-label="DevPilot 产品介绍"><p className="eyebrow">YOUR DEVELOPMENT COPILOT</p><h2>把研发问题，<br />变成有据可查的下一步。</h2><p>连接仓库、项目文档和 Agent 执行过程，在一个工作空间里完成分析与协作。</p><div className="login-features"><article><span>01</span><div><h3>看见执行过程</h3><p>实时查看 Agent、工具调用与检索来源。</p></div></article><article><span>02</span><div><h3>接着上次继续</h3><p>保存多轮会话，从历史任务恢复上下文。</p></div></article><article><span>03</span><div><h3>关键动作由人决定</h3><p>先核对证据与提案，再进行人工审批。</p></div></article></div></section>
      <section className="login-panel">
        <div className="flex items-center gap-3">
          <span className="brand-mark login-brand"><Command size={18} /></span>
          <span className="text-sm font-semibold">DevPilot</span>
        </div>
        <div className="mt-11">
          <p className="eyebrow">WELCOME TO DEVPILOT</p>
          <h1 className="page-title">登录工作空间</h1>
          <p className="mt-2 text-xs leading-6 text-muted-foreground">{demoToken ? "已预填展示账户，点击登录即可查看样例项目。也可以换成自己的访问令牌。" : "使用管理员分配的 DevPilot 访问令牌连接你的授权项目。"}</p>
        </div>
        <form action="/api/session" method="post" className="mt-8 space-y-5">
          {params.error && <p className="login-error" role="alert">{loginErrors[params.error] || "登录未成功。"}</p>}
          <label className="form-label" htmlFor="access-token">访问令牌</label>
          <div className="input-wrap">
            <KeyRound size={16} aria-hidden="true" />
            <input autoComplete="off" className="text-input" defaultValue={demoToken} id="access-token" maxLength={1024} name="token" placeholder="dp_..." required type="password" />
          </div>
          <button className="button button-primary w-full" type="submit">安全登录 <ArrowRight size={15} /></button>
        </form>
        <p className="login-security"><ShieldCheck size={15} />使用访问令牌建立 HttpOnly 会话，登录状态由服务端统一管理。</p>
        <details className="login-help"><summary>如何获取访问令牌？</summary><p>请联系工作空间管理员获取你自己的访问令牌。登录后可使用管理员为你分配的项目和角色。</p></details>
      </section>
    </main>
  );
}
