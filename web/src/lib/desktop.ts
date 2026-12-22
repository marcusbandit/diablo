/** The app around this page on a Mac, Windows or Linux computer (desktop/), and everything the page can ask of it. */
export type DesktopState = {
  version: string;
  platform: string;
  hub: string;
  login: boolean;
  shortcut: string;
  taken: boolean;
  update: { version: string; ready: boolean } | null;
  checking: boolean;
};

export type Desktop = {
  read(): Promise<DesktopState>;
  change(change: { login?: boolean; shortcut?: string }): Promise<DesktopState>;
  show(): Promise<void>;
  update(): Promise<DesktopState>;
  leave(): Promise<void>;
  watch(tell: (state: DesktopState) => void): () => void;
};

/** Null in a browser. */
export const desktop = (): Desktop | null => (typeof window === "undefined" ? null : ((window as { diabloDesktop?: Desktop }).diabloDesktop ?? null));

/** What to call the place this page is in. */
export const HERE = desktop() ? { name: "this computer", title: "This computer", inside: "on this computer" } : { name: "this browser", title: "This browser", inside: "in this browser" };

/** Puts the window in front, also from the tray, where a page cannot bring itself back. */
export function bringUp(): void {
  window.focus();
  void desktop()?.show().catch(() => {});
}

const NAMED: Record<string, string> = { " ": "Space", ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right" };
const KEYS = /^(?:Space|Tab|Enter|Up|Down|Left|Right|Home|End|PageUp|PageDown|Insert|Delete|F\d{1,2})$/;

type Pressed = Pick<KeyboardEvent, "key" | "code" | "metaKey" | "ctrlKey" | "altKey" | "shiftKey">;

/** The keys he holds as the app wants them, or null while they are not a shortcut yet. */
export function shortcutFrom(e: Pressed, mac: boolean): string | null {
  const letter = /^(?:Key|Digit)([A-Z0-9])$/.exec(e.code)?.[1];
  const named = NAMED[e.key] ?? e.key;
  const key = letter ?? (KEYS.test(named) ? named : null);
  const held = [e.metaKey && (mac ? "Command" : "Super"), e.ctrlKey && "Control", e.altKey && "Alt", e.shiftKey && "Shift"].filter(Boolean);
  if (!key || !(e.metaKey || e.ctrlKey || e.altKey) || (held.length < 2 && !/^F\d/.test(key))) return null;
  const keys = [...held, key].join("+");
  return keys === "Alt+F4" ? null : keys;
}

const MAC: Record<string, string> = { Command: "⌘", Control: "⌃", Alt: "⌥", Shift: "⇧" };

/** A shortcut as this system writes it. */
export function shortcutWords(shortcut: string, platform: string): string[] {
  const words: Record<string, string> = platform === "darwin" ? MAC : { Control: "Ctrl", Super: platform === "win32" ? "Win" : "Super" };
  return shortcut.split("+").map((k) => words[k] ?? k);
}
