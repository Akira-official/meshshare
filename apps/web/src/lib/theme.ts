import { createStore } from "./store";

export type Theme = "dark" | "light";
const KEY = "meshshare.theme";

function saved(): Theme {
  try {
    return localStorage.getItem(KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export const themeStore = createStore<Theme>(saved());

export function applyTheme(): void {
  const theme = themeStore.get();
  document.documentElement.classList.toggle("light", theme === "light");
  document.documentElement.classList.toggle("dark", theme === "dark");
}

export function toggleTheme(): void {
  themeStore.set((t) => (t === "dark" ? "light" : "dark"));
  try {
    localStorage.setItem(KEY, themeStore.get());
  } catch {
    /* private mode: the choice just isn't remembered */
  }
  applyTheme();
}
