"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
} from "react";

export type Theme = "light" | "dark" | "system";

export const THEME_STORAGE_KEY = "agentflow-theme";

const VALID_THEMES: readonly Theme[] = ["light", "dark", "system"];

function readStoredTheme(): Theme {
  if (typeof window === "undefined") return "system";
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return (VALID_THEMES as readonly string[]).includes(stored ?? "")
      ? (stored as Theme)
      : "system";
  } catch {
    // Storage can be unavailable (private mode, disabled); fall back safely.
    return "system";
  }
}

function persistTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Best-effort persistence; ignore storage failures.
  }
}

function applyThemeClass(theme: Theme): void {
  if (typeof document === "undefined") return;
  const isDark =
    theme === "dark" ||
    (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const root = document.documentElement;
  root.classList.remove("light", "dark");
  root.classList.add(isDark ? "dark" : "light");
  root.setAttribute("data-theme", theme);
}

// Module-level store so the persisted selection can be read with
// useSyncExternalStore (SSR-safe via a server snapshot) instead of a
// setState-in-effect, which avoids a hydration mismatch on the dropdown.
type Listener = () => void;
const listeners = new Set<Listener>();

function emit(): void {
  for (const listener of listeners) listener();
}

function subscribeThemeStore(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSelectedThemeSnapshot(): Theme {
  return readStoredTheme();
}

function setSelectedTheme(theme: Theme): void {
  persistTheme(theme);
  applyThemeClass(theme);
  emit();
}

const ThemeContext = createContext<{
  theme: Theme;
  setTheme: (theme: Theme) => void;
}>({
  theme: "system",
  setTheme: () => {},
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const theme = useSyncExternalStore(
    subscribeThemeStore,
    getSelectedThemeSnapshot,
    (): Theme => "system"
  );

  // Re-apply the class on mount (idempotent — the pre-paint script already set
  // it) and keep it in sync with live OS preference changes in "system" mode.
  useEffect(() => {
    applyThemeClass(readStoredTheme());
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const handleChange = (): void => {
      if (getSelectedThemeSnapshot() === "system") applyThemeClass("system");
    };
    media.addEventListener("change", handleChange);
    return () => media.removeEventListener("change", handleChange);
  }, []);

  const setTheme = useCallback((next: Theme) => setSelectedTheme(next), []);

  const value = useMemo(() => ({ theme, setTheme }), [theme, setTheme]);

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export const useTheme = () => useContext(ThemeContext);
