import type { Persona } from "../persona";
import type { Disk } from "./disk";
import type { Mark } from "./unread";
import type { Block, Leaving, Message, Need, Question, ReplyLink, Section, Task } from "./wire";

/** The device this app is paired as, and the hub that paired it. */
export type Device = { id: number; name: string; hub: string };

/** A line he wrote that the hub has not taken yet. */
/**
 * `where` is the page and what was open on it when he wrote the line, so he is answered there.
 * `reply` is the line it replies to, `agent` the one he picked to answer it.
 */
export type Outgoing = { clientId: string; section: string; text: string; created: number; state: "queued" | "failed"; error: string | null; files?: Leaving[]; where?: string[]; reply?: ReplyLink; agent?: Persona };

/** How many of a section's newest messages survive a restart. */
export const KEEP = 500;
const RECENT = 40;
const RECENT_MOST = 120;

/** How a line the hub has, with no answer yet, is marked on disk. */
const GIVEN = "given";

/** An ask he answered with a line in Talk, and the line that carries the answer. */
export type Answered = { key: string; clientId: string };

/** How many answered asks the store remembers. */
const ANSWERED_KEPT = 50;

/** How many pairing links the store remembers having tried. */
const LINKS_KEPT = 20;

type Meta = { device: Device | null; hubs: string[]; cursors: Record<string, number>; answered: Answered[]; links: string[]; marks: Record<string, Mark> };
type Den = { questions: Question[]; tasks: Task[]; needs: Need[] | null };

const parse = <T,>(text: string | null, fallback: T): T => {
  if (!text) return fallback;
  try {
    return JSON.parse(text) as T;
  } catch {
    return fallback;
  }
};

const same = (a: Message, b: Message) => a.text === b.text && a.expressive === b.expressive && JSON.stringify(a) === JSON.stringify(b);

/** A client id for a line: unique, and kept across every retry of that line. */
export function newClientId(prefix = "app"): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * The app's own copy of Diablo: sections, the messages it has fetched, the outbox, what needs
 * him and a little about the pairing. Screens draw from it at once, offline too; the network
 * only adds. It never holds the token.
 *
 * Changes stay in memory until `save()`, except the outbox, which is on disk before a line is
 * ever sent, so nothing he writes is lost to a crash.
 */
export class Store {
  private meta: Meta;
  private sectionList: Section[];
  private lines: Outgoing[];
  private given: Outgoing[];
  private den: Den;
  private bySection = new Map<string, Map<number, Message>>();
  private sorted = new Map<string, Message[]>();
  private cuts = new Map<string, number>();
  private wipes = 0;
  private dirty = new Set<string>();
  private fresh = new Map<string, { id: number; sent: boolean }[]>();

  private constructor(
    private readonly disk: Disk,
    raw: { meta: string | null; sections: string | null; outbox: string | null; den: string | null },
  ) {
    this.meta = { device: null, hubs: [], cursors: {}, answered: [], links: [], marks: {}, ...parse<Partial<Meta>>(raw.meta, {}) };
    this.sectionList = parse<Section[]>(raw.sections, []);
    const lines = parse<(Omit<Outgoing, "state"> & { state: string })[]>(raw.outbox, []);
    this.lines = lines.filter((l): l is Outgoing => l.state !== GIVEN);
    this.given = lines.filter((l) => l.state === GIVEN).map((l) => ({ ...l, state: "queued" }));
    this.den = { questions: [], tasks: [], needs: null, ...parse<Partial<Den>>(raw.den, {}) };
  }

  static async open(disk: Disk): Promise<Store> {
    const [meta, sections, outbox, den] = await Promise.all(["meta", "sections", "outbox", "den"].map((k) => disk.read(k)));
    const store = new Store(disk, { meta, sections, outbox, den });
    const ids = store.known();
    const recent = await Promise.all(ids.map((id) => disk.read(`recent:${id}`)));
    ids.forEach((id, i) => {
      const { cut, list } = parse<{ cut: number; list: Message[] }>(recent[i], { cut: 0, list: [] });
      store.bySection.set(id, new Map(list.map((m) => [m.id, m])));
      if (recent[i]) store.cuts.set(id, cut);
    });
    if (!store.cuts.size) await store.rest();
    return store;
  }

  private known(): string[] {
    return [...new Set([...this.sectionList.map((s) => s.id), ...[...this.lines, ...this.given].map((l) => l.section)])];
  }

  private resting: Promise<void> | null = null;

  rest(): Promise<void> {
    return (this.resting ??= this.readRest().catch((error) => {
      this.resting = null;
      throw error;
    }));
  }

  private async readRest(): Promise<void> {
    const wipes = this.wipes;
    for (const id of this.known()) {
      const text = await this.disk.read(`messages:${id}`);
      if (wipes !== this.wipes) return;
      const list = parse<Message[]>(text, []);
      const held = this.bySection.get(id);
      this.bySection.set(id, new Map([...list.filter((m) => !held?.has(m.id)).map((m): [number, Message] => [m.id, m]), ...(held ?? [])]));
      this.sorted.delete(id);
      if (this.cuts.has(id) || !list.length) continue;
      this.cuts.set(id, this.messages(id).at(-RECENT - 1)?.id ?? 0);
      this.dirty.add(`recent:${id}`);
    }
  }

  private touch(section: string, id: number): void {
    this.sorted.delete(section);
    this.dirty.add(`${id > (this.cuts.get(section) ?? 0) ? "recent" : "messages"}:${section}`);
  }

  // ---- pairing --------------------------------------------------------------------------

  get device(): Device | null {
    return this.meta.device;
  }

  setDevice(device: Device | null): void {
    this.meta.device = device;
    this.dirty.add("meta");
  }

  /** The hubs the paired hub named, in its order. */
  get hubs(): string[] {
    return this.meta.hubs;
  }

  setHubs(list: string[]): void {
    this.meta.hubs = list;
    this.dirty.add("meta");
  }

  /** A pairing link the hub already answered once. Its code works once, so it never pairs again. */
  triedLink(key: string): boolean {
    return this.meta.links.includes(key);
  }

  addTriedLink(key: string): void {
    this.meta.links = [...this.meta.links.filter((k) => k !== key), key].slice(-LINKS_KEPT);
    this.dirty.add("meta");
  }

  // ---- asks answered through Talk -------------------------------------------------------

  /** Asks he answered with a line, newest last, so they stay answered across a restart. */
  get answered(): Answered[] {
    return this.meta.answered;
  }

  addAnswered(key: string, clientId: string): void {
    this.meta.answered = [...this.meta.answered.filter((a) => a.key !== key), { key, clientId }].slice(-ANSWERED_KEPT);
    this.dirty.add("meta");
  }

  /** The line that carried an answer is gone, so the ask waits again. */
  dropAnswered(clientId: string): void {
    if (!this.meta.answered.some((a) => a.clientId === clientId)) return;
    this.meta.answered = this.meta.answered.filter((a) => a.clientId !== clientId);
    this.dirty.add("meta");
  }

  // ---- sections and messages ------------------------------------------------------------

  get sections(): Section[] {
    return this.sectionList;
  }

  /** The hub's list is the truth: what it no longer lists is gone here too. */
  setSections(list: Section[]): void {
    this.sectionList = [...list].sort((a, b) => (a.position ?? 0) - (b.position ?? 0));
    this.dirty.add("sections");
  }

  /** A section's messages, oldest first. */
  messages(section: string): Message[] {
    let list = this.sorted.get(section);
    if (!list) this.sorted.set(section, (list = [...(this.bySection.get(section)?.values() ?? [])].sort((a, b) => a.id - b.id)));
    return list;
  }

  has(section: string, id: number): boolean {
    return this.bySection.get(section)?.has(id) ?? false;
  }

  /**
   * Keeps messages from the hub by id, a newer copy replacing an older one, and drops every
   * outbox line the hub already has: his message carries the client id it went with.
   * Returns how many were new.
   */
  addMessages(section: string, list: Message[]): number {
    if (!list.length) return 0;
    let held = this.bySection.get(section);
    if (!held) this.bySection.set(section, (held = new Map()));
    let added = 0;
    const taken = new Set<string>();
    const fresh = this.fresh.get(section) ?? [];
    for (const m of list) {
      const clientId = m.meta?.client_id;
      if (!held.has(m.id)) {
        added += 1;
        fresh.push({ id: m.id, sent: m.role === "user" && this.lines.some((l) => l.clientId === String(clientId)) });
      }
      const was = held.get(m.id);
      if (!was || !same(was, m)) {
        held.set(m.id, m);
        this.touch(section, m.id);
      }
      this.withdraw(section, held, m);
      if (m.role === "user" && clientId != null) taken.add(String(clientId));
    }
    this.fresh.set(section, fresh);
    if (taken.size && this.lines.some((l) => taken.has(l.clientId))) {
      this.given = [...this.given, ...this.lines.filter((l) => taken.has(l.clientId))];
      this.lines = this.lines.filter((l) => !taken.has(l.clientId));
      this.dirty.add("outbox");
    }
    return added;
  }

  /**
   * The hub marks what an edit or a regenerate replaced with `superseded_by`, but only on
   * messages this app already pulled and never pulls again. So the new message withdraws them
   * here: an edit takes the old message and everything after it, a regenerate the old reply.
   */
  private withdraw(section: string, held: Map<number, Message>, m: Message): void {
    const edits = Number(m.meta?.edits ?? 0);
    const regenerates = Number(m.meta?.regenerates ?? 0);
    const mark = (id: number) => {
      const old = held.get(id);
      if (!old || old.meta?.superseded_by != null) return;
      held.set(id, { ...old, meta: { ...old.meta, superseded_by: m.id } });
      this.touch(section, id);
    };
    if (edits > 0) for (const id of held.keys()) if (id >= edits && id < m.id) mark(id);
    if (regenerates > 0) mark(regenerates);
  }

  /** The id the next pull of a section starts after, or null before its first pull. */
  cursor(section: string): number | null {
    return this.meta.cursors[section] ?? null;
  }

  setCursor(section: string, id: number): void {
    if (id > (this.meta.cursors[section] ?? 0)) {
      this.meta.cursors[section] = id;
      this.dirty.add("meta");
    }
  }

  takeFresh(section: string): { id: number; sent: boolean }[] {
    const list = this.fresh.get(section) ?? [];
    this.fresh.delete(section);
    return list;
  }

  get marks(): Record<string, Mark> {
    return this.meta.marks;
  }

  setMark(section: string, mark: Mark): void {
    this.meta.marks = { ...this.meta.marks, [section]: mark };
    this.dirty.add("meta");
  }

  oldest(section: string): number | null {
    return this.messages(section)[0]?.id ?? null;
  }

  /** Puts a question's newest state into every stored reply that carries it. */
  patchQuestion(question: Question): void {
    for (const [section, held] of this.bySection) {
      for (const m of held.values()) {
        const objects = m.meta?.objects;
        if (!Array.isArray(objects) || !objects.some((o: Block) => o?.kind === "question" && o.id === question.id)) continue;
        const next = objects.map((o: Block) => (o?.kind === "question" && o.id === question.id ? { ...o, ...question, kind: "question" } : o));
        held.set(m.id, { ...m, meta: { ...m.meta, objects: next } });
        this.touch(section, m.id);
      }
    }
  }

  // ---- the outbox -----------------------------------------------------------------------

  /** Every line not taken yet, in the order he wrote them. */
  get outbox(): Outgoing[] {
    return this.lines;
  }

  /** Lines the hub has whose turn is not known to have ended: one that fails there is kept nowhere but here. */
  get handed(): Outgoing[] {
    return this.given;
  }

  async enqueue(section: string, text: string, clientId: string, files: Leaving[] = [], created = Date.now() / 1000, where: string[] = [], reply?: ReplyLink, agent?: Persona | null): Promise<Outgoing> {
    const line = this.queue(section, text, clientId, files, created, where, reply, agent);
    await this.writeOutbox();
    return line;
  }

  queue(section: string, text: string, clientId: string, files: Leaving[] = [], created = Date.now() / 1000, where: string[] = [], reply?: ReplyLink, agent?: Persona | null): Outgoing {
    const line: Outgoing = { clientId, section, text, created, state: "queued", error: null, ...(files.length ? { files } : {}), ...(where.length ? { where } : {}), ...(reply ? { reply } : {}), ...(agent ? { agent } : {}) };
    this.lines = [...this.lines, line];
    this.dirty.add("outbox");
    return line;
  }

  /** The line comes back if the hub had taken it: one whose turn failed there is kept nowhere but here. */
  async markFailed(line: Outgoing, error: string): Promise<void> {
    const failed: Outgoing = { ...line, state: "failed", error };
    const held = this.lines.some((l) => l.clientId === line.clientId);
    this.lines = held ? this.lines.map((l) => (l.clientId === line.clientId ? failed : l)) : [...this.lines, failed];
    this.given = this.given.filter((l) => l.clientId !== line.clientId);
    const said = this.bySection.get(line.section);
    for (const m of said?.values() ?? []) {
      if (m.role !== "user" || String(m.meta?.client_id) !== line.clientId) continue;
      said!.delete(m.id);
      this.touch(line.section, m.id);
    }
    await this.writeOutbox();
  }

  async setFiles(clientId: string, files: Leaving[]): Promise<void> {
    this.lines = this.lines.map((l) => (l.clientId === clientId ? { ...l, files } : l));
    await this.writeOutbox();
  }

  async retry(clientId: string): Promise<void> {
    this.lines = this.lines.map((l) => (l.clientId === clientId ? { ...l, state: "queued", error: null } : l));
    await this.writeOutbox();
  }

  async drop(clientId: string): Promise<void> {
    this.lines = this.lines.filter((l) => l.clientId !== clientId);
    this.given = this.given.filter((l) => l.clientId !== clientId);
    await this.writeOutbox();
  }

  async writeOutbox(): Promise<void> {
    this.dirty.delete("outbox");
    await this.disk.write("outbox", this.serialize("outbox"));
  }

  // ---- what needs him -------------------------------------------------------------------

  get questions(): Question[] {
    return this.den.questions;
  }

  get tasks(): Task[] {
    return this.den.tasks;
  }

  get needs(): Need[] | null {
    return this.den.needs;
  }

  setNeeds(list: Need[] | null): void {
    this.den = { ...this.den, needs: list };
    this.dirty.add("den");
  }

  setQuestions(list: Question[]): void {
    this.den = { ...this.den, questions: list };
    this.dirty.add("den");
  }

  setTasks(list: Task[]): void {
    this.den = { ...this.den, tasks: list };
    this.dirty.add("den");
  }

  /** One card from the event stream: replaces its old copy, or joins the list first. */
  patchTask(task: Task): void {
    this.setTasks([task, ...this.den.tasks.filter((t) => t.id !== task.id)]);
  }

  // ---- lifecycle ------------------------------------------------------------------------

  /** Forgets what one hub sent, for an app paired with a different one. The outbox stays. */
  forgetHub(): void {
    this.wipes += 1;
    this.resting = Promise.resolve();
    for (const id of new Set([...this.bySection.keys(), ...this.known()])) {
      this.dirty.add(`messages:${id}`);
      this.dirty.add(`recent:${id}`);
    }
    this.bySection.clear();
    this.sorted.clear();
    this.cuts.clear();
    this.fresh.clear();
    this.meta.cursors = {};
    this.meta.marks = {};
    this.den = { questions: [], tasks: [], needs: null };
    this.sectionList = [];
    this.given = [];
    for (const key of ["meta", "den", "sections", "outbox"]) this.dirty.add(key);
  }

  /** Forgets everything, his unsent lines too, for a device that is no longer paired. */
  async forgetAll(): Promise<void> {
    this.forgetHub();
    this.meta.answered = [];
    this.meta.device = null;
    this.lines = [];
    await this.writeOutbox();
    await this.save();
  }

  /** Writes every change since the last save. The outbox goes as it is at that moment, never as it was when the save began. */
  async save(): Promise<void> {
    const wipes = this.wipes;
    await this.rest().catch(() => undefined);
    if (wipes !== this.wipes) return this.save();
    if (this.resting) this.roll();
    const keys = [...this.dirty].filter((key) => key !== "outbox" && (this.resting || !key.startsWith("messages:")));
    const held = [...this.dirty].filter((key) => !keys.includes(key));
    this.dirty.clear();
    for (const key of held) this.dirty.add(key);
    const rows = keys.map((key) => [key, this.serialize(key)] as const);
    const old = ([key]: readonly [string, string]) => key.startsWith("messages:");
    await Promise.all(rows.filter(old).map(([key, text]) => this.disk.write(key, text)));
    if (wipes !== this.wipes) return this.save();
    await Promise.all([...rows.filter((row) => !old(row)).map(([key, text]) => this.disk.write(key, text)), this.dirty.has("outbox") ? this.writeOutbox() : undefined]);
  }

  private roll(): void {
    for (const key of [...this.dirty]) {
      if (!key.startsWith("recent:")) continue;
      const section = key.slice("recent:".length);
      const recent = this.recent(section);
      if (recent.length <= RECENT_MOST) continue;
      this.cuts.set(section, recent[recent.length - RECENT - 1].id);
      this.dirty.add(`messages:${section}`);
    }
  }

  private recent(section: string): Message[] {
    const cut = this.cuts.get(section) ?? 0;
    return cut ? this.messages(section).filter((m) => m.id > cut) : this.messages(section);
  }

  private serialize(key: string): string {
    if (key === "meta") return JSON.stringify(this.meta);
    if (key === "sections") return JSON.stringify(this.sectionList);
    if (key === "outbox") return JSON.stringify([...this.lines, ...this.given.map((l) => ({ ...l, state: GIVEN }))]);
    if (key === "den") return JSON.stringify(this.den);
    const section = key.slice(key.indexOf(":") + 1);
    const cut = this.cuts.get(section) ?? 0;
    if (key.startsWith("recent:")) return JSON.stringify({ cut, list: this.recent(section) });
    return JSON.stringify(this.messages(section).slice(-KEEP).filter((m) => m.id <= cut));
  }
}
