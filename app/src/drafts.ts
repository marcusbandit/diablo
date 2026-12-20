import type { Disk } from "./engine/disk";
import type { Source } from "./engine/vault";
import type { Attached, Leaving, ReplyLink } from "./engine/wire";

/** The hub's limits: bytes in one file, and files in one message. */
export const FILE_BYTES = 20 * 1024 * 1024;
export const PER_MESSAGE = 8;

/** Uploads on their way at once: each holds its whole file in memory. */
const AT_ONCE = 2;

/** A photo or file he picked. `read` gives its bytes when they are needed, `path` is where it is on the phone. */
export type Picked = { name: string; type: string; size: number; uri: string | null; path?: string; read: () => Promise<BodyInit> };

/**
 * One on its way into a message. `local` names the app's own copy: with one it can go at any time, and
 * the copy goes up whenever the hub is there. `big` and `empty` never go, `failed` goes again on a tap.
 */
export type Tile = Picked & { key: string; state: "sending" | "ready" | "failed" | "big" | "empty"; kept: Attached | null; local: string | null };

/** The app's own storage for what he picked, and the disk the drafts themselves are on. */
export type Keeping = {
  keep: (name: string, from: Source) => Promise<string>;
  letGo: (local: string) => void;
  upload: (local: string, name: string, type: string) => Promise<Attached>;
  uri: (local: string) => string | null;
  disk: Disk | null;
};

const KEY = "drafts";
const SHOOTING = "drafts:shooting";
const SAVE_MS = 400;

type Written = Record<string, { text: string; reply: ReplyLink | null; tiles: { name: string; type: string; size: number; picture: boolean; local: string; kept: Attached | null }[] }>;

/**
 * What he has written and attached in one conversation but not sent. `over` once more were picked
 * than fit; `reply` is the line it will reply to.
 */
export type Draft = { text: string; tiles: Tile[]; over: boolean; reply: ReplyLink | null };

const NONE: Draft = { text: "", tiles: [], over: false, reply: null };

/** Something to send, and nothing still on its way. */
export const sendable = (d: Draft) => (d.text.trim().length > 0 || d.tiles.length > 0) && d.tiles.every((t) => t.state === "ready");

/**
 * His unsent messages, one per conversation, shared by every place that can write in it: a fold
 * or a step from the den into Talk keeps the words and the files. A file is copied and uploads the
 * moment it is picked, so sending mostly only names it.
 */
export class Drafts {
  private held: Record<string, Draft> = {};
  private listeners = new Set<() => void>();
  private next = 1;
  private loaded = false;
  private shot = false;
  private going = 0;
  private line: (() => Promise<void>)[] = [];

  private saving: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private readonly upload: (name: string, type: string, bytes: BodyInit) => Promise<Attached>,
    private readonly own: Keeping | null = null,
  ) {}

  /**
   * Brings back what he had not sent when the app was closed, once: the app's screen can go and come back
   * with this still here. Answers the copies it still needs.
   */
  async load(): Promise<string[]> {
    if (!this.loaded) await this.restore();
    return Object.values(this.held).flatMap((d) => d.tiles.flatMap((t) => (t.local ? [t.local] : [])));
  }

  private async restore(): Promise<void> {
    this.loaded = true;
    const text = await this.own?.disk?.read(KEY).catch(() => null);
    let was: Written = {};
    try {
      was = text ? (JSON.parse(text) as Written) : {};
    } catch {
      // a draft that cannot be read is an empty one
    }
    for (const [section, w] of Object.entries(was)) {
      const tiles = w.tiles
        .filter((t) => this.own!.uri(t.local))
        .map((t): Tile => ({ name: t.name, type: t.type, size: t.size, uri: t.picture ? this.own!.uri(t.local) : null, read: async () => new ArrayBuffer(0), key: `f${this.next++}`, state: "ready", kept: t.kept, local: t.local }));
      const d = this.get(section);
      this.set(section, { ...d, text: d.text || w.text, reply: d.reply ?? w.reply, tiles: [...tiles, ...d.tiles].slice(0, PER_MESSAGE) });
    }
  }

  /** Remembers which conversation the camera is open for and since when, as Android may close the app behind it. */
  async shooting(section: string | null): Promise<void> {
    const disk = this.own?.disk;
    this.shot = true;
    if (disk) await (section == null ? disk.remove(SHOOTING) : disk.write(SHOOTING, `${Date.now()} ${section}`)).catch(() => undefined);
  }

  /** The conversation the camera was open for when the app was closed. Null when this run of the app opened it, which hears by itself. */
  async shotFor(): Promise<{ section: string; since: number } | null> {
    const held = this.shot ? null : await this.own?.disk?.read(SHOOTING).catch(() => null);
    const [, since, section] = held?.match(/^(\d+) (.+)$/) ?? [];
    return section ? { section, since: Number(since) } : null;
  }

  clear() {
    for (const d of Object.values(this.held)) for (const t of d.tiles) if (t.local) this.own?.letGo(t.local);
    this.held = {};
    void this.save();
    for (const fn of this.listeners) fn();
  }

  get = (section: string): Draft => this.held[section] ?? NONE;

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };

  write(section: string, text: string) {
    this.set(section, { ...this.get(section), text });
  }

  /** Makes the next message a reply to `link`, or a plain one again with null. */
  replyTo(section: string, link: ReplyLink | null) {
    const d = this.get(section);
    if (d.reply?.id === link?.id) return;
    this.set(section, { ...d, reply: link });
  }

  attach(section: string, picked: Picked[]) {
    const d = this.get(section);
    const room = PER_MESSAGE - d.tiles.length;
    const tiles = picked.slice(0, room).map((p): Tile => ({ ...p, key: `f${this.next++}`, state: p.size > FILE_BYTES ? "big" : p.size === 0 ? "empty" : "sending", kept: null, local: null }));
    this.set(section, { ...d, tiles: [...d.tiles, ...tiles], over: picked.length > room });
    for (const t of tiles) if (t.state === "sending") void this.start(section, t);
  }

  again(section: string, key: string) {
    const t = this.get(section).tiles.find((x) => x.key === key);
    if (t?.state !== "failed") return;
    this.patch(section, key, { state: "sending" });
    void this.start(section, t);
  }

  remove(section: string, key: string) {
    const d = this.get(section);
    const local = d.tiles.find((t) => t.key === key)?.local;
    this.set(section, { ...d, tiles: d.tiles.filter((t) => t.key !== key), over: false });
    if (local) this.own?.letGo(local);
  }

  /** The finished message, and an empty field after it. Null while it cannot go. */
  take(section: string): { text: string; files: Leaving[]; reply: ReplyLink | null } | null {
    const d = this.get(section);
    if (!sendable(d)) return null;
    this.set(section, NONE);
    void this.save();
    const leaving = (t: Tile): Leaving => ({ ...(t.kept ?? { id: "", name: t.name, size: t.size, media_type: t.type }), ...(t.local ? { local: t.local } : {}) });
    return { text: d.text.trim(), files: d.tiles.map(leaving), reply: d.reply };
  }

  /** Every file is copied at once, so the message can go; only the uploads wait for each other. */
  private async start(section: string, t: Tile) {
    const local = (await this.own?.keep(t.name, t.path ? { uri: t.path } : { bytes: t.read }).catch(() => null)) ?? null;
    if (local) {
      if (!this.here(section, t)) return this.own!.letGo(local);
      this.patch(section, t.key, { state: "ready", local });
    }
    this.line.push(() => this.send(section, t, local));
    this.go();
  }

  private here = (section: string, t: Tile) => this.get(section).tiles.some((x) => x.key === t.key);

  private go() {
    while (this.going < AT_ONCE && this.line.length) {
      this.going += 1;
      void this.line.shift()!().finally(() => {
        this.going -= 1;
        this.go();
      });
    }
  }

  private async send(section: string, t: Tile, local: string | null) {
    if (!this.here(section, t)) return;
    try {
      const kept = local ? await this.own!.upload(local, t.name, t.type) : await this.upload(t.name, t.type, await t.read());
      this.patch(section, t.key, { state: "ready", kept });
    } catch (e) {
      const status = (e as { status?: number } | null)?.status;
      const state = status === 413 ? "big" : status === 400 ? "empty" : local ? "ready" : "failed";
      this.patch(section, t.key, { state });
    }
  }

  private patch(section: string, key: string, change: Partial<Tile>) {
    const d = this.get(section);
    if (d.tiles.some((t) => t.key === key)) this.set(section, { ...d, tiles: d.tiles.map((t) => (t.key === key ? { ...t, ...change } : t)) });
  }

  private set(section: string, d: Draft) {
    this.held = { ...this.held, [section]: d };
    if (this.own?.disk) this.saving ??= setTimeout(() => void this.save(), SAVE_MS);
    for (const fn of this.listeners) fn();
  }

  private async save(): Promise<void> {
    if (this.saving) clearTimeout(this.saving);
    this.saving = null;
    const out: Written = {};
    for (const [section, d] of Object.entries(this.held)) {
      const tiles = d.tiles.flatMap((t) => (t.local && t.state === "ready" ? [{ name: t.name, type: t.type, size: t.size, picture: !!t.uri, local: t.local, kept: t.kept }] : []));
      if (d.text || d.reply || tiles.length) out[section] = { text: d.text, reply: d.reply, tiles };
    }
    await this.own?.disk?.write(KEY, JSON.stringify(out)).catch(() => undefined);
  }
}
