export const SHORTCUT = "Control+Shift+D";

const MODIFIERS = ["Command", "Super", "Control", "Alt", "Shift"];
const KEY = /^(?:[A-Z0-9]|F(?:[1-9]|1\d|2[0-4])|Space|Tab|Enter|Up|Down|Left|Right|Home|End|PageUp|PageDown|Insert|Delete|[-=[\]\\;',./`])$/;

/** A shortcut as Electron takes it, or null when it is not one that may be held for the whole computer. */
export function readShortcut(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const parts = value.split("+");
  const key = parts.pop() ?? "";
  const held = new Set(parts);
  if (held.size !== parts.length || parts.some((p) => !MODIFIERS.includes(p)) || !KEY.test(key)) return null;
  if (!parts.some((p) => p !== "Shift")) return null;
  return [...MODIFIERS.filter((m) => held.has(m)), key].join("+");
}
