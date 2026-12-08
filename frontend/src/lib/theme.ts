// Theme choice (spec 015 AC-6): System follows the OS; Light and Dark set data-theme on <html>,
// which index.css reads. Remembered on this device only.

import { useCallback, useEffect, useState } from "react";
import { STORAGE_PREFIX } from "./storage";

export type Theme = "system" | "light" | "dark";

const KEY = `${STORAGE_PREFIX}theme`;

function read(): Theme {
  try {
    const value = localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function applyTheme(theme: Theme = read()): void {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(read);
  useEffect(() => applyTheme(theme), [theme]);
  const choose = useCallback((next: Theme) => {
    try {
      if (next === "system") localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, next);
    } catch {
      // Storage blocked: the choice lasts for this page only.
    }
    setTheme(next);
  }, []);
  return [theme, choose];
}
