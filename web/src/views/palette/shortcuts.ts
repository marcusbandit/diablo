import { WORDS } from "../../lib/words";

const W = WORDS.shortcuts;

export type Shortcut = { keys: string; does: string };

/** What the shortcut list shows. Add a line here for every shortcut a view takes. */
export const SHORTCUTS: { title: string; keys: Shortcut[] }[] = [
  {
    title: W.group_everywhere,
    keys: [
      { keys: "Ctrl K", does: W.palette },
      { keys: "Ctrl /", does: W.list },
      { keys: "Esc", does: W.close },
    ],
  },
  {
    title: W.group_writing,
    keys: [
      { keys: "Enter", does: W.send },
      { keys: "Shift Enter", does: W.newline },
    ],
  },
];

type Press = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">;

/** Which panel a key press opens, or null. Shift is let through on /, which needs it on many keyboards. */
export function panelFor(e: Press): "palette" | "shortcuts" | null {
  if (e.altKey || e.ctrlKey === e.metaKey) return null;
  if (e.key === "/") return "shortcuts";
  return !e.shiftKey && e.key.toLowerCase() === "k" ? "palette" : null;
}

const MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

export function keyNames(keys: string): string[] {
  return keys.split(" ").map((k) => (MAC && k === "Ctrl" ? "Cmd" : k));
}
