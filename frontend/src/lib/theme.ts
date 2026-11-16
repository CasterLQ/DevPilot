export type Theme = "light" | "dark";
export const THEME_STORAGE_KEY = "devpilot:theme";
const eventName = "devpilot:theme-changed";
export const THEME_INIT_SCRIPT = `(()=>{let theme="light";try{if(localStorage.getItem("${THEME_STORAGE_KEY}")==="dark")theme="dark"}catch{}document.documentElement.dataset.theme=theme})()`;
export function currentTheme(): Theme { return typeof document !== "undefined" && document.documentElement.dataset.theme === "dark" ? "dark" : "light"; }
export function setTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem(THEME_STORAGE_KEY, theme); } catch { /* Keep current-page switching available. */ }
  window.dispatchEvent(new Event(eventName));
}
export function subscribeTheme(listener: () => void) {
  const changed = (event: StorageEvent) => {
    if (event.key !== THEME_STORAGE_KEY && event.key !== null) return;
    document.documentElement.dataset.theme = event.newValue === "dark" ? "dark" : "light"; listener();
  };
  window.addEventListener(eventName, listener); window.addEventListener("storage", changed);
  return () => { window.removeEventListener(eventName, listener); window.removeEventListener("storage", changed); };
}
export const serverTheme = (): Theme => "light";
