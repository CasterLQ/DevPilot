"use client";
import { useSyncExternalStore } from "react";
import { Moon, Sun } from "lucide-react";
import { currentTheme, serverTheme, setTheme, subscribeTheme } from "@/lib/theme";
export function ThemeToggle() {
  const theme = useSyncExternalStore(subscribeTheme, currentTheme, serverTheme);
  const label = theme === "light" ? "切换为深色主题" : "切换为浅色主题";
  return <button type="button" className="theme-toggle" aria-label={label} title={label} onClick={() => setTheme(theme === "light" ? "dark" : "light")}>
    {theme === "light" ? <Moon size={16} aria-hidden="true" /> : <Sun size={16} aria-hidden="true" />}<span>{theme === "light" ? "深色" : "浅色"}</span>
  </button>;
}
