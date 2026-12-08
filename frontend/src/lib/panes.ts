// Layout state for the study workspace (spec 015): whether a side pane is collapsed
// (remembered on this device) and whether the screen is wide enough for side panes.

import { useCallback, useEffect, useState } from "react";
import { STORAGE_PREFIX } from "./storage";

export function usePersistentFlag(name: string, initial = false): [boolean, (value: boolean) => void] {
  const key = `${STORAGE_PREFIX}${name}`;
  const [value, setValue] = useState<boolean>(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored === null ? initial : stored === "1";
    } catch {
      return initial;
    }
  });
  const set = useCallback(
    (next: boolean) => {
      try {
        localStorage.setItem(key, next ? "1" : "0");
      } catch {
        // Storage blocked: remembered for this page only.
      }
      setValue(next);
    },
    [key],
  );
  return [value, set];
}

export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const list = window.matchMedia(query);
    const onChange = () => setMatches(list.matches);
    onChange();
    list.addEventListener("change", onChange);
    return () => list.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}

/** Side panes from 1024 px (Tailwind `lg`). */
export const WIDE = "(min-width: 1024px)";
