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
  edits?: number;
  replyTo?: number;
};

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
