import { ArrowRight, Command, KeyRound, ShieldCheck } from "lucide-react";

const loginErrors: Record<string, string> = {
  origin: "登录请求来源无效，请刷新页面后重试。",
  request: "登录请求格式无效。",
  token: "请输入访问令牌。",
  credentials: "访问令牌无效，或账号没有可访问的项目。",
  backend: "暂时无法连接 DevPilot 后端，请稍后重试。",
};

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const params = await searchParams;
  return (
    <main className="login-page">
      <section className="login-panel">
        <div className="flex items-center gap-3">
          <span className="brand-mark login-brand"><Command size={18} /></span>
          <span className="text-sm font-semibold">DevPilot</span>
        </div>
        <div className="mt-11">
          <p className="eyebrow">LOCAL ACCESS</p>
          <h1 className="page-title">登录工作空间</h1>
          <p className="mt-2 text-xs leading-6 text-muted-foreground">使用管理员分配的 DevPilot 访问令牌连接你的授权项目。</p>
        </div>
        <form action="/api/session" method="post" className="mt-8 space-y-5">
          {params.error && <p className="login-error" role="alert">{loginErrors[params.error] || "登录未成功。"}</p>}
          <label className="form-label" htmlFor="access-token">访问令牌</label>
          <div className="input-wrap">
            <KeyRound size={16} aria-hidden="true" />
            <input autoComplete="off" className="text-input" id="access-token" maxLength={1024} name="token" placeholder="dp_..." required type="password" />
          </div>
          <button className="button button-primary w-full" type="submit">安全登录 <ArrowRight size={15} /></button>
        </form>
        <p className="login-security"><ShieldCheck size={15} />令牌仅由服务端校验，并保存在加密的 HttpOnly 会话中。</p>
      </section>
    </main>
  );
}
