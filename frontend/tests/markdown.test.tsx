import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { SafeMarkdown } from "@/features/workspace/safe-markdown";

it("renders markdown without raw HTML, active scripts or unsafe links", () => {
  const { container } = render(<SafeMarkdown text={'# 报告\n\n**结论**\n\n<script>alert(1)</script>\n\n[危险](javascript:alert%281%29)\n\n[来源](https://example.com)\n\n![tracking](https://example.com/pixel)'} />);
  expect(screen.getByRole("heading", { name: "报告" })).toBeInTheDocument();
  expect(container.querySelector("script")).toBeNull();
  expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
  expect(container.querySelector("img")).toBeNull();
  expect(screen.getByRole("link", { name: "来源" })).toHaveAttribute("rel", "noreferrer noopener");
});
