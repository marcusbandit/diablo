import { useFocusEffect, usePathname } from "expo-router";
import { useCallback, useEffect } from "react";
import { AppState } from "react-native";

import { assist } from "../modules/diablo-assist";

/**
 * Where he is in the app, per section: the page, then the sheet, item or field open on it, as
 * short parts ("Workout", "Logging Pull-ups", "Weight field"). A line he sends from a section
 * carries its place, so Diablo answers about what is in front of him. Voice in the app carries
 * it too, through the assistant, while the app is in front.
 */
const places = new Map<string, string[]>();
let shown: { section: string; parts: string[]; path: string } | null = null;

const tell = () => {
  if (shown && AppState.currentState === "active") assist.setWhere(shown.section, shown.parts);
  else assist.setWhere(null, []);
};

export const where = {
  get: (section: string): string[] => places.get(section) ?? [],
  set(section: string, parts: string[], path: string) {
    const clean = parts.map((p) => p.trim()).filter(Boolean);
    places.set(section, clean);
    shown = { section, parts: clean, path };
    tell();
  },
  /** The page in front changed. Voice opened over a page still speaks from it; any other page does not. */
  follow(path: string) {
    if (path === "/voice" || !shown || shown.path === path) return;
    shown = null;
    tell();
  },
  clear(section: string) {
    places.delete(section);
    if (shown?.section === section) shown = null;
    tell();
  },
};

AppState.addEventListener("change", tell);

/** Keeps a section's place current while its page is in front; closing the page forgets it. */
export function useWhere(section: string, parts: string[]) {
  const path = usePathname();
  const key = parts.join("\u0000");
  useFocusEffect(
    useCallback(() => {
      where.set(section, key.split("\u0000"), path);
    }, [section, key, path]),
  );
  useEffect(() => () => where.clear(section), [section]);
}
