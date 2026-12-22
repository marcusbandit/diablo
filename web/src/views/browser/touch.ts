import type { BrowserTouch } from "@diablo/hub";

const KEYS = new Set(["Enter", "Escape", "Tab", "Backspace", "Delete", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"]);
const HEAD = 230;

/** How large the page is made for the room there is: a narrow window gets the page a phone would. */
export function sizeFor(room: number, tall: number): { width: number; height: number } {
  return { width: Math.round(Math.min(Math.max(room - 24, 340), 1280)), height: Math.round(Math.min(Math.max(tall - HEAD, 420), 900)) };
}

/** What a key he presses over the page does there. Shortcuts of his own browser stay his. */
export function pressed(e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; isComposing?: boolean }): BrowserTouch | null {
  if (e.ctrlKey || e.metaKey || e.isComposing) return null;
  if (KEYS.has(e.key)) return { do: "key", text: e.key };
  return [...e.key].length === 1 ? { do: "type", text: e.key } : null;
}
