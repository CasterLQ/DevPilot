import type { Metadata } from "next";
import { connection } from "next/server";
import { headers } from "next/headers";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

import "@/styles/globals.css";
import { AppShell } from "@/components/app-shell";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "DevPilot | 研发协作平台",
  description: "DevPilot 研发任务、Agent 执行和审批工作空间",
};

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  await connection();
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="zh-CN" data-theme="light" suppressHydrationWarning>
      <head><script nonce={nonce} dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} /></head>
      <body>
        <Providers><AppShell>{children}</AppShell></Providers>
      </body>
    </html>
  );
}
