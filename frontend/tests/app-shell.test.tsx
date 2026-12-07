import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";

vi.mock("next/navigation", () => ({ usePathname: () => "/dashboard", useRouter: () => ({ replace: vi.fn() }) }));
vi.mock("@/hooks/use-identity", () => ({ useIdentity: () => ({ data: undefined, isLoading: false, isError: false }) }));
vi.mock("@/components/module-boundary", () => ({ ModuleBoundary: ({ children }: { children: ReactNode }) => children }));

import { AppShell } from "@/components/app-shell";

afterEach(cleanup);

describe("AppShell", () => {
  it("groups product destinations and labels the authorized data scope", () => {
    render(
      <QueryClientProvider client={new QueryClient()}><AppShell>
        <h1>工作台</h1>
      </AppShell></QueryClientProvider>,
    );

    expect(screen.getByRole("navigation", { name: "主导航" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Agent 工作台/ })).toHaveAttribute("href", "/workspace");
    expect(screen.getByRole("link", { name: /审批中心/ })).toHaveAttribute("href", "/approvals");
    expect(screen.getByText("数据按当前授权范围展示")).toBeInTheDocument();
  });

  it("collapses and restores the desktop sidebar", () => {
    const { container } = render(<QueryClientProvider client={new QueryClient()}><AppShell><h1>工作台</h1></AppShell></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "折叠侧边栏" }));
    expect(container.querySelector(".app-frame")).toHaveAttribute("data-sidebar-collapsed", "true");
    expect(screen.getByRole("heading", { name: "工作台" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "展开侧边栏" }));
    expect(container.querySelector(".app-frame")).toHaveAttribute("data-sidebar-collapsed", "false");
  });

  it("opens and closes the mobile navigation independently", () => {
    render(<QueryClientProvider client={new QueryClient()}><AppShell><h1>工作台</h1></AppShell></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "打开导航" }));
    expect(screen.getByRole("complementary", { name: "移动端导航" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "打开导航" })).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(screen.getByRole("button", { name: "关闭导航" }));
    expect(screen.queryByRole("complementary", { name: "移动端导航" })).not.toBeInTheDocument();
  });
});
