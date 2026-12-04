import type { Attached } from "./engine/wire";

/** The hub's limits: bytes in one file, and files in one message. */
export const FILE_BYTES = 20 * 1024 * 1024;
export const PER_MESSAGE = 8;

/** A photo or file he picked. `read` gives its bytes when they are needed. */
export type Picked = { name: string; type: string; size: number; uri: string | null; read: () => Promise<BodyInit> };

/** One on its way into a message. `big` never uploads, `failed` uploads again on a tap. */
export type Tile = Picked & { key: string; state: "sending" | "ready" | "failed" | "big"; kept: Attached | null };

/** What he has written and attached in one conversation but not sent. `over` once more were picked than fit. */
export type Draft = { text: string; tiles: Tile[]; over: boolean };

const NONE: Draft = { text: "", tiles: [], over: false };

/** Something to send, and nothing still on its way. */
export const sendable = (d: Draft) => (d.text.trim().length > 0 || d.tiles.length > 0) && d.tiles.every((t) => t.state === "ready");

/**
 * His unsent messages, one per conversation, shared by every place that can write in it: a fold
 * or a step from the den into Talk keeps the words and the files. A file uploads the moment it
 * is picked, so sending only names it.
 */
export class Drafts {
  private held: Record<string, Draft> = {};
  private listeners = new Set<() => void>();
  private next = 1;

  constructor(private readonly upload: (name: string, type: string, bytes: BodyInit) => Promise<Attached>) {}

  get = (section: string): Draft => this.held[section] ?? NONE;

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };

  write(section: string, text: string) {
    this.set(section, { ...this.get(section), text });
  }

  attach(section: string, picked: Picked[]) {
    const d = this.get(section);
    const room = PER_MESSAGE - d.tiles.length;
    const tiles = picked.slice(0, room).map((p): Tile => ({ ...p, key: `f${this.next++}`, state: p.size > FILE_BYTES ? "big" : "sending", kept: null }));
    this.set(section, { ...d, tiles: [...d.tiles, ...tiles], over: picked.length > room });
    for (const t of tiles) if (t.state === "sending") void this.send(section, t);
  }

  again(section: string, key: string) {
    const t = this.get(section).tiles.find((x) => x.key === key);
    if (t?.state !== "failed") return;
    this.patch(section, key, { state: "sending" });
    void this.send(section, t);
  }

  remove(section: string, key: string) {
    const d = this.get(section);
    this.set(section, { ...d, tiles: d.tiles.filter((t) => t.key !== key), over: false });
  }

  /** The finished message, and an empty field after it. Null while it cannot go. */
  take(section: string): { text: string; files: Attached[] } | null {
    const d = this.get(section);
    if (!sendable(d)) return null;
    this.set(section, NONE);
    return { text: d.text.trim(), files: d.tiles.map((t) => t.kept!) };
  }

  private async send(section: string, t: Tile) {
    try {
      const kept = await this.upload(t.name, t.type, await t.read());
      this.patch(section, t.key, { state: "ready", kept });
    } catch (e) {
      this.patch(section, t.key, { state: (e as { status?: number } | null)?.status === 413 ? "big" : "failed" });
    }
  }

  private patch(section: string, key: string, change: Partial<Tile>) {
    const d = this.get(section);
    if (d.tiles.some((t) => t.key === key)) this.set(section, { ...d, tiles: d.tiles.map((t) => (t.key === key ? { ...t, ...change } : t)) });
  }

  private set(section: string, d: Draft) {
    this.held = { ...this.held, [section]: d };
    for (const fn of this.listeners) fn();
  }
}
