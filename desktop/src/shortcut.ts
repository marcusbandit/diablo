export const SHORTCUT = "Control+Shift+D";

const MODIFIERS = ["Command", "Super", "Control", "Alt", "Shift"];
const KEY = /^(?:[A-Z0-9]|F(?:[1-9]|1\d|2[0-4])|Space|Tab|Enter|Up|Down|Left|Right|Home|End|PageUp|PageDown|Insert|Delete|[-=[\]\\;',./`])$/;

/**
 * A shortcut as Electron takes it, or null when it is not one that may be held for the whole computer. One
 * key held down is enough only for F1 to F24: Control+V and its like belong to every other program.
 */
export function readShortcut(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const parts = value.split("+");
  const key = parts.pop() ?? "";
  const held = new Set(parts);
  if (held.size !== parts.length || parts.some((p) => !MODIFIERS.includes(p)) || !KEY.test(key)) return null;
  if (!parts.some((p) => p !== "Shift") || (parts.length < 2 && !/^F\d/.test(key))) return null;
  const keys = [...MODIFIERS.filter((m) => held.has(m)), key].join("+");
  return keys === "Alt+F4" ? null : keys;
}
