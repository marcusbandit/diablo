import type { Message, UploadedFile } from "@diablo/hub";
import { clientIdOf } from "./messages";

/**
 * Lines on their way to the hub, kept in the browser until the hub has them, so a reload or a lost
 * connection never eats one. Each keeps its client id: the hub answers an id once, however often it
 * arrives.
 */
export type Outgoing = {
  clientId: string;
  text: string;
  ts: number;
  state: "sending" | "failed";
  error?: string;
  attachments?: string[];
  files?: UploadedFile[];
  edits?: number;
  replyTo?: number;
  /** Sent with Ctrl+Enter: before every other line, and what runs is stopped. */
  now?: boolean;
};

/** The lines still open once the hub's rows are known: one that is answered or in its queue is done, one the hub does not
 * have and that is not on its way (`flying`) was not sent. */
export function stillOpen(lines: Outgoing[], rows: Message[], flying: Set<string>, queued = new Set<string>()): Outgoing[] {
  const answered = new Set(rows.filter((m) => m.role === "assistant" || m.meta?.answered_by != null).map(clientIdOf));
  const stored = new Set(rows.map(clientIdOf));
  return lines
    .filter((line) => !answered.has(line.clientId) && !queued.has(line.clientId))
    .map((line) => (line.state === "sending" && !stored.has(line.clientId) && !flying.has(line.clientId) ? { ...line, state: "failed" } : line));
}

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

const key = (section: string) => `diablo.outbox.${section}`;

function local(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** What did not reach the hub before this page opened. None of it is on its way any more. */
export function readOutbox(section: string, store: Store | null = local()): Outgoing[] {
  try {
    const list = JSON.parse(store?.getItem(key(section)) ?? "[]");
    if (!Array.isArray(list)) return [];
    return list
      .filter((x) => x && typeof x.clientId === "string" && typeof x.text === "string")
      .map((x) => ({ ...x, state: "failed" as const }));
  } catch {
    return [];
  }
}

export function writeOutbox(section: string, lines: Outgoing[], store: Store | null = local()): void {
  try {
    if (lines.length) store?.setItem(key(section), JSON.stringify(lines));
    else store?.removeItem(key(section));
  } catch {
    // full or blocked: the lines still live in the page
  }
}
