import type { Found } from "./find.ts";

export type Update = { version: string; ready: boolean };

/** What the hub's page may know about the app around it. */
export type DesktopState = {
  version: string;
  platform: string;
  hub: string;
  login: boolean;
  /** "" when he turned it off. */
  shortcut: string;
  /** Another app holds the shortcut. */
  taken: boolean;
  update: Update | null;
  checking: boolean;
};

/** Everything the hub's page can ask of the computer. web/src/lib/desktop.ts has the same list. */
export type DesktopCalls = {
  read(): Promise<DesktopState>;
  change(change: { login?: boolean; shortcut?: string }): Promise<DesktopState>;
  show(): Promise<void>;
  /** Looks for a new version, or takes the one that was found. */
  update(): Promise<DesktopState>;
  /** Forgets this hub and goes back to choosing one. */
  leave(): Promise<void>;
  watch(tell: (state: DesktopState) => void): () => void;
};

export type ConnectNow = { hub: string | null; words: Record<string, string> };

export type ConnectCalls = {
  now(): Promise<ConnectNow>;
  find(): Promise<Found[]>;
  open(input: string): Promise<{ error: "unread" | "silent" | null }>;
};

export const CALLS = {
  read: "desktop:read",
  change: "desktop:change",
  show: "desktop:show",
  update: "desktop:update",
  leave: "desktop:leave",
  now: "connect:now",
  find: "connect:find",
  open: "connect:open",
} as const;

export const CHANGED = "desktop:changed";
