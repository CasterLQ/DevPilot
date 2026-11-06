"use client";

import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { useState, type ReactNode } from "react";

function CodeBlock({ children }: { children?: ReactNode }) {
  const [copied, setCopied] = useState(false);
  return <div className="markdown-code"><button type="button" className="text-link" onClick={async (event) => {
    const text = event.currentTarget.parentElement?.querySelector("pre")?.textContent ?? "";
    try { await navigator.clipboard.writeText(text); setCopied(true); } catch { setCopied(false); }
  }}>{copied ? "已复制" : "复制代码"}</button><pre>{children}</pre></div>;
}

export function SafeMarkdown({ text }: { text: string }) {
  return <div className="safe-markdown"><Markdown skipHtml remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}
    urlTransform={(url) => /^(https?:\/\/|mailto:|#)/i.test(url) ? url : ""}
    components={{
      a: ({ href, children }) => href ? <a href={href} target="_blank" rel="noreferrer noopener">{children}</a> : <span>{children}</span>,
      img: ({ alt }) => <span>{alt ? `[图片：${alt}]` : "[图片]"}</span>,
      pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
    }}>{text}</Markdown></div>;
}
