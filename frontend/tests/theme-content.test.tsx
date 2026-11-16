import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ThemeToggle } from "@/components/theme-toggle";
import { THEME_INIT_SCRIPT, THEME_STORAGE_KEY } from "@/lib/theme";
import { TaskComposer } from "@/features/workspace/task-composer";

afterEach(() => { cleanup(); localStorage.clear(); document.documentElement.dataset.theme = "light"; vi.restoreAllMocks(); });
it("defaults to light, persists the choice and applies it before the next render", () => {
  document.documentElement.dataset.theme = "light";
  render(<ThemeToggle />);
  fireEvent.click(screen.getByRole("button", { name: "切换为深色主题" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  cleanup(); document.documentElement.dataset.theme = "light";
  new Function(THEME_INIT_SCRIPT)();
  render(<ThemeToggle />);
  expect(screen.getByRole("button", { name: "切换为浅色主题" })).toBeInTheDocument();
  act(() => window.dispatchEvent(new StorageEvent("storage", { key: THEME_STORAGE_KEY, newValue: "light" })));
  expect(document.documentElement.dataset.theme).toBe("light");
});
it("still changes the current theme when browser storage is blocked", () => {
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
  new Function(THEME_INIT_SCRIPT)();
  render(<ThemeToggle />);
  fireEvent.click(screen.getByRole("button", { name: "切换为深色主题" }));
  expect(document.documentElement.dataset.theme).toBe("dark");
});
it("task examples only fill the composer, preserve user text and respect run permission", () => {
  const submit = vi.fn();
  const view = render(<TaskComposer busy={false} enabled onSubmit={submit} onStop={() => {}} />);
  fireEvent.change(screen.getByLabelText("研发任务内容"), { target: { value: "我的具体约束" } });
  fireEvent.click(screen.getByRole("button", { name: "填入仓库风险分析" }));
  expect((screen.getByLabelText("研发任务内容") as HTMLTextAreaElement).value).toContain("我的具体约束");
  expect((screen.getByLabelText("研发任务内容") as HTMLTextAreaElement).value).toContain("最近");
  expect(submit).not.toHaveBeenCalled();
  view.rerender(<TaskComposer busy={false} enabled={false} onSubmit={submit} onStop={() => {}} />);
  expect(screen.getByRole("button", { name: "填入仓库风险分析" })).toBeDisabled();
});
