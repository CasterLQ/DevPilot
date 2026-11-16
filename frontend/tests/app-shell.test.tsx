import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

vi.mock("next/navigation", () => ({ usePathname: () => "/dashboard", useRouter: () => ({ replace: vi.fn() }) }));

import { AppShell } from "@/components/app-shell";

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
});
