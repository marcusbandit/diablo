import type { Voice } from "../cues";
import type { Persona } from "../persona";
import type { Spoken } from "../practiceVoice.types";
import type { Disk, Secrets } from "./disk";
import { Hub, HubError, type Fetch, type HookNaming, type HookRecipe, type HookRecipeBody } from "./hub";
import { emptyWatch, LOAD_EVERY_MS, loaded, missed, reached, readWatch, restarting, type HubWatch } from "./hubload";
import { flush, judge, turnMessages, type Verdict } from "./outbox";
import { hubList, hubUrl, readPairing } from "./pair";
import { newClientId, Store, type Device, type Outgoing } from "./store";
import { Kept } from "./kept";
import { Talks } from "./talks";
import { LiveReplies, type LiveReply } from "./turns";
import { S } from "../strings";
import { arrived, elsewhere, hidden, left, reach, said, seenTo, startAt, type Arrival, type Mark } from "./unread";
import type { WebTouch, WebView, AppRelease, ApprovalRule, Attached, CameraStatus, ChatReply, ClaudeAuth, Block, BusyTurn, Fact, FactDetail, HubEvent, LiveWords, MemoryExport, MemoryFact, MemoryPage, Message, Need, Leaving, Question, Reason, Reminder, ReplyLink, Resolved, Section, Task, Trip } from "./wire";
import { AHEAD, empty, isPicture, memoryShelf, picturesOf, shelfName, trim, type Source, type Vault } from "./vault";

/** Where the hub watch is kept on disk. */
const WATCH_KEY = "hubwatch";

/** How far back a reply's voice is asked for again. */
const UNVOICED_S = 24 * 3600;
const UNVOICED_LINES = 30;

/** A reply to a line older than this only shows: nothing speaks up long after he asked. */
const ALOUD_S = 30 * 60;

/** The main conversation, the one the den talks in. */
export const MAIN = "diablo";

/** The hub's conversation behind a section: the main one, or `sec-<id>`. */
export const convOf = (section: string) => (section === MAIN ? "main" : `sec-${section}`);
const SHARE_MS = 1000;
const LEAVE_MS = 1000;
const FROZEN_MS = 150_000;
const HEARD_MS = 25_000;
const HANDOVER_MS = 5000;

export type Look = { section: string; seeing: boolean; atEnd: boolean; who: string | null };

/** Where live words go that answer the Japanese practice question. */
const PRACTICE = "practice";

/**
 * Where the app stands with the hub. `starting` until the first round has run, `unpaired`
 * when a hub answers but this device has no token, `refused` when the hub stopped knowing it.
 */
export type LinkState = "starting" | "online" | "offline" | "unpaired" | "refused";

/** One line of a conversation: from the hub, or his own still in the outbox. */
export type Shown = {
  key: string;
  id: number | null;
  role: string;
  text: string;
  /** Unix seconds. */
  ts: number;
  meta: Record<string, unknown> | null;
  persona: string | null;
  /** `live` is a line he is still saying at his desk. */
  state: "sent" | "queued" | "sending" | "failed" | "live";
  clientId: string | null;
  error: string | null;
  /** It waits for a hub that can take it: the one answering takes no files. */
  held?: boolean;
  turn?: string;
  expressive?: string | null;
  voice?: Voice | null;
};

/** A turn running in one section, from the event stream. `since` is when it began, unix seconds. */
export type Turn = { state: "thinking" | "doing"; step: string; tool: string; since: number };

export type Pairing = {
  working: boolean;
  error: string | null;
  /** A link named a hub this app does not know; it pairs only once he says yes. */
  confirm: { host: string; code: string } | null;
};

export type EngineState = {
  /** The store has been read: screens can draw. */
  ready: boolean;
  link: LinkState;
  /** The hub answering right now, or null. */
  hub: string | null;
  hubs: string[];
  device: Device | null;
  sections: Section[];
  /** Each section's lines, oldest first. */
  conversations: Record<string, Shown[]>;
  unread: Record<string, number | null>;
  /** Questions that wait for him and can be answered here, newest first. */
  questions: Question[];
  /** Keys of the asks he answered with a line in Talk; they stay out of Needs you. */
  answered: string[];
  needs: Need[] | null;
  tasks: Task[];
  /** Every turn the hub runs right now, whatever started it. */
  busy: BusyTurn[];
  turns: Record<string, Turn>;
  /** The client id of the line on its way to the hub. */
  sending: string | null;
  /** A reply just landed. */
  speaking: boolean;
  /** Goes up each time the hub says a module's panel changed, so a room can read it again. */
  panelTick: Record<string, number>;
  /** Goes up each time his memory changed on the hub, from any client or his own learning. */
  memoryTick: number;
  /** Goes up each time the Japanese practice moved on the hub, spoken at the desk or typed here. */
  practiceTick: number;
  /** The answer he is saying out loud to the practice question right now. */
  practiceLive: LiveWords | null;
  /** Claude's sign-in on the hub, or null until a hub that has one answered. */
  claude: ClaudeAuth | null;
  pairing: Pairing;
  /** The hub's last load snapshot, when it last answered, and the stretches it did not. */
  hubWatch: HubWatch;
};

/** A call that did not go through: the hub's own words, and its status, 0 when it never answered. */
export type Failed = { error: string; status: number };

/**
 * Reading replies aloud, on a device that can (modules/diablo-assist). `waiting` is told while a
 * line of his is on its way, so the device stays awake for its reply. `asked` is when he sent the
 * line, in seconds. Nothing here may hold a line or its reply up.
 */
export type ReadAloud = {
  on(): boolean;
  waiting(on: boolean): void;
  say(reply: { id: number; text: string; persona: string | null; asked: number }): void;
};

const SILENT: ReadAloud = { on: () => false, waiting: () => undefined, say: () => undefined };

export type EngineOptions = {
  disk: Disk;
  secrets: Secrets;
  fetch: Fetch;
  /** Hubs to try after the ones pairing named: Metro's development hubs, or the browser's own origin. */
  hubs: string[];
  learnHubs?: boolean;
  /** How this device is named on the hub. */
  deviceName: string;
  /** How the hub names where a line came from: `phone`, `web`. */
  source: string;
  /** Rounds while online; the event stream does the real work in between. */
  pollMs?: number;
  slackMs?: number;
  handoverMs?: number;
  /** Rounds while no hub answers. */
  retryMs?: number;
  /** A dropped event stream comes back after this. */
  streamRetryMs?: number;
  /** Seconds between the hub's keepalives on the stream. */
  pingS?: number;
  /** How long his face shows he is talking after a reply lands. */
  speakMs?: number;
  /** Reads the replies to what he sends from here out loud, while he has that on. */
  aloud?: ReadAloud;
  /** Where files he attached and pictures he has seen are kept. */
  vault?: Vault;
  /** Told when lines start to wait and when none do, so the device can send them with the app closed. */
  later?: (waiting: boolean) => void;
  stuckMs?: number;
  leaveMs?: number;
  shareMs?: number;
};

/** What changed here while the lists of what needs him were being read: ids, and whole lists the stream sent. */
type DenRead = { questions: Set<string>; tasks: Set<string>; dealt: Set<string>; needs: boolean; busy: boolean };

/** A line the hub has been handed and has not answered yet. */
type Post = { line: Outgoing; abort: AbortController; taken: () => void; gone: boolean };

const DENIED_MS = 10 * 60_000;
/** A kept file nothing names any more is let go once it is this old, in seconds. */
const LEFT_S = 24 * 3600;
/** How soon a send asks whether the hub has its line, and how long it waits between asking at most. */
const TAKEN_MS = 700;
const TURNS_MS = 250;
const TAKEN_MOST_MS = 5000;
const DELIVER_MS = 9 * 60_000;
/** A send from before the app was closed gets this long to come through before it starts over. */
const STUCK_MS = 30_000;

function failed(error: unknown): Failed {
  return error instanceof HubError ? { error: error.message, status: error.status } : { error: String(error), status: 0 };
}

/** What a pairing link is remembered by once the hub answered it. */
const linkKey = (code: string, host: string | null) => `${host ?? ""} ${code}`;

const unique = (list: string[]) => [...new Set(list.map((h) => h.replace(/\/+$/, "")))];

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

const keep = <T>(was: T, next: T): T => (was === next || JSON.stringify(was) === JSON.stringify(next) ? was : next);
/** The list as read, with what changed here since as it is here: a new one in front, one that left stays gone. */
const newer = <T extends { id: string }>(read: T[], here: T[], changed: Set<string>): T[] => {
  if (!changed.size) return read;
  const mine = new Map(here.filter((x) => changed.has(x.id)).map((x) => [x.id, x]));
  const known = new Set(read.map((x) => x.id));
  return [...[...mine.values()].filter((x) => !known.has(x.id)), ...read.flatMap((x) => (changed.has(x.id) ? (mine.get(x.id) ?? []) : x))];
};

const quietly = (q: Question, answer: { choices?: number[]; text?: string; always?: boolean }) =>
  !answer.always && !answer.text?.trim() && !!answer.choices?.length && answer.choices.every((c) => q.quiet?.includes(c));

/** Questions he can answer here: still pending, and not one the old web chat has to answer. */
const answerable = (q: Question) => (q.state == null || q.state === "pending") && !String(q.conv ?? "").startsWith("web-");

const visible = (s: Section) => !s.deleted && (!s.hidden || s.id === MAIN);

/**
 * The app's link to Diablo. It keeps a store that screens draw from at once, offline too, and
 * brings it up to date from the first hub that answers: a round on start, on every return to
 * the foreground and after a dropped stream, and the event stream in between. Lines he writes
 * go into the outbox first and leave in order once a hub takes them.
 *
 * Platform free: the disk, the keystore and fetch are handed in, so the tests run it against a
 * fake hub.
 */
export class Engine {
  /** Called when the hub asks the phone to report its status and location now. */
  onPhoneRequest: (() => void) | null = null;
  readonly talks = new Talks();
  readonly written = new LiveReplies();
  readonly rooms: Kept;
  private store!: Store;
  private token: string | null = null;
  private listeners = new Set<() => void>();
  private hub: Hub | null = null;
  private foreground = true;
  private started = false;
  private stopped = false;
  private running = false;
  private again = false;
  private flushing = false;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private saveTimer: ReturnType<typeof setTimeout> | null = null;
  private speakTimer: ReturnType<typeof setTimeout> | null = null;
  /** What he is saying at his desk right now, by the client id its message will have. */
  private live = new Map<string, { words: LiveWords; timer: ReturnType<typeof setTimeout> }>();
  /** Stored lines that were shown while he said them keep the key they had then. */
  private wasLive = new Set<string>();
  private stream: { controller: AbortController; base: string; watchdog: ReturnType<typeof setTimeout> | null } | null = null;
  private flushTimer: ReturnType<typeof setTimeout> | null = null;
  /** The sends on their way by client id, aborted when the hub they went to is gone so the lines go again. */
  private posts = new Map<string, Post>();
  /** Files on their way up, by the name of their copy, so a file never goes up twice at once. */
  private uploads = new Map<string, { hub: Hub; abort: AbortController; done: Promise<Attached> }>();
  /** The copy a file on the hub was made from, until the copy is let go. */
  private copies = new Map<string, string>();
  private fetching = new Map<string, Promise<void>>();
  /** Pictures the hub did not give, so they are not asked for again and again. */
  private denied = new Map<string, number>();
  private ahead = false;
  /** Lines written here since the app opened: the stored one keeps the key it had while it waited. */
  private mine = new Set<string>();
  private told = false;
  /** The device is sending with the app closed, and that run's own answer says whether to come again. */
  private delivering = 0;
  private delivery: Promise<boolean> | null = null;
  /** Bumped when what a hub sent is wiped, so an answer or a picture on its way then does not stay. */
  private wipes = 0;
  private wiped = new Set<() => void>();
  /** Bumped by reconnect: a send run from before it can no longer touch the outbox. */
  private flushRun = 0;
  private hubsFrom: string | null = null;
  /** Bumped by every pairing and unpairing, so a whoami from before it names no hubs. */
  private pairings = 0;
  private flushTries = 0;
  /** The device was told a reply is on its way that will be read aloud. */
  private awaited = false;
  /** When he sent a failed line again, in seconds, by its client id. */
  private readonly resent = new Map<string, number>();
  /** Answers to questions on their way to the hub. */
  private answering = 0;
  private nudging = 0;
  private readonly o: Required<EngineOptions>;
  private isOpen = false;
  private markOpen!: () => void;
  /** Resolves once the store is read. Everything he does waits for it, so nothing is dropped. */
  private readonly opened = new Promise<void>((resolve) => {
    this.markOpen = () => {
      this.isOpen = true;
      resolve();
    };
  });

  private looks = new Map<string, Look>();
  private leaving = new Map<string, ReturnType<typeof setTimeout>>();
  private behind = true;
  private away = 0;
  private ticked = Date.now();
  private attended = true;
  private reads: Record<string, number> | null = null;
  private pulls = new Map<string, { now: Promise<void>; next: Promise<void> | null; wanted: number[] | null }>();
  private replyKeys = new Map<number, string>();
  private wordy = new Map<string, string>();
  private newestAt = new Map<string, number>();
  private handovers = new Map<string, ReturnType<typeof setTimeout>>();
  private readingTurns: object | null = null;
  private denReads = new Set<DenRead>();
  /** What he just dealt with: a list the hub sent before it heard of that does not bring it back. */
  private dealing = new Set<string>();
  private denAsked = 0;
  private denTaken = 0;
  private rows = new WeakMap<Message, Shown>();
  private shareTimer: ReturnType<typeof setTimeout> | null = null;

  state: EngineState = {
    ready: false,
    link: "starting",
    hub: null,
    hubs: [],
    device: null,
    sections: [],
    conversations: {},
    unread: {},
    questions: [],
    answered: [],
    needs: null,
    tasks: [],
    busy: [],
    turns: {},
    sending: null,
    speaking: false,
    panelTick: {},
    memoryTick: 0,
    practiceTick: 0,
    practiceLive: null,
    claude: null,
    pairing: { working: false, error: null, confirm: null },
    hubWatch: emptyWatch(),
  };

  constructor(options: EngineOptions) {
    this.o = { pollMs: 60_000, slackMs: 8 * 60_000, handoverMs: HANDOVER_MS, retryMs: 15_000, streamRetryMs: 3000, pingS: 30, speakMs: 2500, leaveMs: LEAVE_MS, shareMs: SHARE_MS, aloud: SILENT, vault: { out: memoryShelf(), seen: null }, later: () => undefined, stuckMs: STUCK_MS, learnHubs: false, ...options };
    this.rooms = new Kept(this.o.disk);
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  };

  /** Hears when what the hub sent has to go, for whoever keeps some of it in memory. */
  whenWiped = (fn: () => void) => {
    this.wiped.add(fn);
    return () => void this.wiped.delete(fn);
  };

  getState = () => this.state;

  private set(patch: Partial<EngineState>) {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((fn) => fn());
  }

  async start(): Promise<void> {
    if (this.started) return;
    this.started = true;
    const reading = this.o.secrets.get().catch(() => null);
    void this.rooms.open().catch(() => undefined);
    const [store, watch] = await Promise.all([Store.open(this.o.disk), this.o.disk.read(WATCH_KEY).catch(() => null)]);
    this.store = store;
    for (const [section, mark] of Object.entries(store.marks)) this.mark(section, hidden(mark));
    for (const { id } of store.sections) if (!store.marks[id] && store.messages(id).length) this.mark(id, startAt(this.newest(id)));
    this.set({
      ready: true,
      hubs: this.hubs(),
      answered: store.answered.map((a) => a.key),
      device: store.device,
      sections: store.sections,
      questions: store.questions.filter(answerable),
      tasks: store.tasks,
      needs: store.needs,
      hubWatch: readWatch(watch),
    });
    this.showAll();
    this.token = await reading;
    if (!this.token && store.device) this.set({ device: null });
    this.markOpen();
    void store.rest().then(() => this.showAll(), () => undefined);
    if (this.foreground) this.tellLater();
    this.kick();
  }

  /** Stops every timer and the stream, and writes what is left. For tests and teardown. */
  async stop(): Promise<void> {
    this.stopped = true;
    this.stopStream();
    for (const t of [this.timer, this.saveTimer, this.speakTimer, this.flushTimer, this.shareTimer, ...this.leaving.values(), ...this.handovers.values()]) if (t) clearTimeout(t);
    if (this.store) await this.store.save();
    await this.rooms.save().catch(() => undefined);
  }

  /** The app came to the front or went away. Away, it holds no stream and runs no rounds. */
  setForeground(on: boolean) {
    if (on === this.foreground) return;
    this.foreground = on;
    if (on) {
      this.fallBehind();
      for (const { section } of this.looks.values()) this.see(section);
      this.kick();
      return;
    }
    for (const { section } of this.looks.values()) this.change(section, hidden);
    this.stopStream();
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    void this.store?.save();
    void this.rooms.save().catch(() => undefined);
    this.told = false;
    this.tellLater();
  }

  /** Runs a round now, or right after the one running. */
  kick() {
    if (!this.started || this.stopped || !this.foreground || !this.store || !this.isOpen) return;
    if (this.running) {
      this.again = true;
      return;
    }
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    void this.round();
  }

  // ---- what he has read -------------------------------------------------------------------

  look(pane: string, look: Look | null) {
    const was = this.looks.get(pane);
    if (was && look && was.section === look.section && was.seeing === look.seeing && was.atEnd === look.atEnd && was.who === look.who) return;
    if (look) this.looks.set(pane, look);
    else this.looks.delete(pane);
    if (was && was.section !== look?.section) this.leave(was.section);
    if (look) this.see(look.section);
  }

  setAttended(on: boolean) {
    this.attended = on;
    if (on) this.shareSoon();
  }

  private looking(section: string): Look[] {
    return [...this.looks.values()].filter((l) => l.section === section);
  }

  private leave(section: string) {
    clearTimeout(this.leaving.get(section));
    const timer = setTimeout(() => {
      this.leaving.delete(section);
      if (!this.looking(section).length) this.change(section, left);
    }, this.o.leaveMs);
    this.leaving.set(section, timer);
  }

  private fallBehind() {
    this.behind = true;
    this.away += 1;
  }

  private mark(section: string, mark: Mark): boolean {
    if (this.store.marks[section] === mark) return false;
    this.store.setMark(section, mark);
    this.saveSoon();
    if (mark.share) this.shareSoon();
    return true;
  }

  private change(section: string, how: (m: Mark) => Mark) {
    const held = this.store?.marks[section];
    if (held && this.mark(section, how(held))) this.set({ unread: this.unread() });
  }

  private unread(): Record<string, number | null> {
    return keep(this.state.unread, Object.fromEntries(Object.entries(this.store.marks).map(([section, m]) => [section, m.line])));
  }

  private newest(section: string): number {
    return this.store.messages(section).at(-1)?.id ?? 0;
  }

  private see(section: string) {
    if (!this.store || !this.foreground) return;
    const looks = this.looking(section).filter((l) => l.seeing && l.atEnd);
    if (looks.length) this.change(section, (m) => looks.reduce((held, look) => seenTo(held, reach(held, this.facing(section, look.who))), m));
  }

  private facing(section: string, who: string | null) {
    return this.store.messages(section).map((m) => ({ id: m.id, theirs: m.role === "assistant" && m.meta?.superseded_by == null, shown: who == null || who === this.speaker(m) }));
  }

  private speaker(m: Message): string {
    return (m.persona || m.meta?.persona) === "milim" ? "milim" : "diablo";
  }

  private takeIn(section: string) {
    const held = this.store.marks[section];
    if (!held) return;
    const fresh = this.store.takeFresh(section);
    if (!fresh.length) return;
    const byId = new Map(this.store.messages(section).map((m) => [m.id, m]));
    const looks = this.foreground ? this.looking(section).filter((l) => l.seeing) : [];
    const list = fresh.flatMap(({ id, sent }): Arrival[] => {
      const m = byId.get(id);
      if (!m || m.meta?.superseded_by != null) return [];
      const from = m.role === "assistant" ? "theirs" : m.role === "user" && !sent && m.source !== "schedule" ? "own" : "other";
      const seen = !this.behind && looks.some((l) => l.atEnd && (l.who == null || l.who === this.speaker(m)));
      return [{ id, from, seen, open: !this.behind && looks.length > 0 }];
    });
    this.mark(section, arrived(held, list));
  }

  private async syncReads(hub: Hub) {
    try {
      this.reads = await hub.readMarks();
      for (const [section, id] of Object.entries(this.reads)) this.readElsewhere(section, id);
    } catch (error) {
      this.reads = null;
      const status = error instanceof HubError ? error.status : 0;
      if (status === 0 || status === 401 || status === 403) throw error;
    }
  }

  private readElsewhere(section: string, id: number) {
    const theirs = this.store.messages(section).filter((m) => m.role === "assistant").map((m) => m.id);
    this.change(section, (m) => elsewhere(m, id, theirs));
  }

  private shareSoon() {
    if (this.shareTimer || this.stopped || !this.attended) return;
    this.shareTimer = setTimeout(() => {
      this.shareTimer = null;
      void this.share();
    }, this.o.shareMs);
  }

  private async share() {
    const hub = this.hub;
    if (!hub || !this.token || !this.reads || !this.attended) return;
    for (const [section, mark] of Object.entries(this.store.marks)) {
      if (!mark.share) continue;
      try {
        if ((await hub.markRead(section, mark.read)) < mark.read) continue;
      } catch {
        continue;
      }
      const now = this.store.marks[section];
      if (now?.share && now.read === mark.read) this.mark(section, { ...now, share: false });
    }
  }

  // ---- talking --------------------------------------------------------------------------

  /**
   * Queues a line and sends it once a hub takes it. A line that answers an ask names it with
   * `answers`, so the ask stays answered across a restart until that line is thrown away. `agent` is the one he
   * picked to answer; without it the hub decides.
   */
  async send(text: string, section = MAIN, answers?: string, files: Leaving[] = [], where: string[] = [], reply?: ReplyLink, agent?: Persona | null): Promise<void> {
    const line = text.trim();
    if (!line && !files.length) return;
    if (!this.isOpen) await this.opened;
    const clientId = newClientId(this.o.source);
    if (answers) {
      this.store.addAnswered(answers, clientId);
      this.set({ answered: this.store.answered.map((a) => a.key) });
    }
    for (const f of files) if (f.id && f.local) this.copies.set(f.id, f.local);
    this.store.queue(section, line, clientId, files, undefined, where, reply, agent);
    this.change(section, said);
    this.show(section);
    await this.store.writeOutbox().catch(() => undefined);
    this.tellLater();
    this.awaitAloud();
    void this.flushOutbox();
  }

  /** The line that carries his answer to an ask while the hub has not taken it, or null once it has. */
  answerLine(key: string): { clientId: string; state: "queued" | "failed"; error: string | null } | null {
    const held = this.store?.answered.find((a) => a.key === key);
    const line = held && this.store.outbox.find((l) => l.clientId === held.clientId);
    return line ? { clientId: line.clientId, state: line.state, error: line.error } : null;
  }

  async retry(clientId: string): Promise<void> {
    await this.opened;
    const line = this.store.outbox.find((l) => l.clientId === clientId);
    if (!line) return;
    this.resent.set(clientId, Date.now() / 1000);
    await this.store.retry(clientId);
    this.show(line.section);
    this.tellLater();
    this.awaitAloud();
    void this.flushOutbox();
  }

  /**
   * Starts the link over: the send on its way and the stream are dropped, lines that failed go
   * back in the queue, and the hubs are asked again at once. What is queued goes once one answers.
   */
  async reconnect(): Promise<void> {
    await this.opened;
    this.restartSends();
    if (this.flushTimer) clearTimeout(this.flushTimer);
    this.flushTimer = null;
    this.flushTries = 0;
    for (const l of this.store.outbox) if (l.state === "failed") await this.store.retry(l.clientId);
    this.set({ sending: null });
    this.stopStream();
    this.hub = null;
    this.showAll();
    this.kick();
  }

  /** Takes back a line the hub does not have. One already handed over is the hub's to keep. */
  async discard(clientId: string): Promise<void> {
    await this.opened;
    const line = this.store.outbox.find((l) => l.clientId === clientId);
    if (!line || this.posts.has(clientId)) return;
    await this.store.drop(clientId);
    for (const f of line.files ?? []) if (f.local) this.letGo(f.local);
    this.tellLater();
    this.store.dropAnswered(clientId);
    this.set({ answered: this.store.answered.map((a) => a.key) });
    this.saveSoon();
    this.show(line.section);
    this.settleAloud();
  }

  /** Ends the turn running in a section. */
  async stopTurn(section = MAIN): Promise<boolean> {
    return (await this.hub?.stopTurn(section).catch(() => false)) ?? false;
  }

  /**
   * Answers a question and waits for the turn it starts. Null when it went through, else why
   * not. The question leaves Needs you at once and comes back if the hub did not take it. A pick
   * that only marks it done, puts it off or clears it starts no turn, so nothing thinks or speaks.
   */
  async answer(question: Question, answer: { choices?: number[]; text?: string; always?: boolean }): Promise<string | null> {
    const hub = this.hub;
    if (!hub) return "The hub has to be there to take an answer.";
    const section = question.section ?? MAIN;
    const had = this.state.questions.some((q) => q.id === question.id);
    this.set({ questions: this.state.questions.filter((q) => q.id !== question.id) });
    const need = this.unneed(question.id);
    const { wipes } = this;
    this.dealing.add(question.id);
    const restore = () => {
      this.dealing.delete(question.id);
      if (wipes !== this.wipes) return;
      if (had && !this.state.questions.some((q) => q.id === question.id)) this.set({ questions: [question, ...this.state.questions] });
      need();
    };
    if (quietly(question, answer)) return this.tapped(hub, () => hub.answer(question.id, answer, newClientId(this.o.source), this.o.source), question.id, restore);
    this.setTurn(section, { state: "thinking", step: "", tool: "" });
    this.answering += 1;
    this.awaitAloud();
    const asked = Date.now() / 1000;
    try {
      const reply = await hub.answer(question.id, answer, newClientId(this.o.source), this.o.source, this.readsAloud());
      try {
        await this.pull(hub, section);
      } finally {
        this.readAloud(reply, asked);
      }
      return null;
    } catch (error) {
      restore();
      void this.syncDen(hub).catch(() => undefined);
      return error instanceof HubError ? error.message : "The hub did not take the answer.";
    } finally {
      this.dealing.delete(question.id);
      this.setTurn(section, null);
      this.answering -= 1;
      this.settleAloud();
    }
  }

  async dismissTask(id: string): Promise<string | null> {
    const hub = this.hub;
    if (!hub) return "The hub has to be there to take an answer.";
    const need = this.unneed(id);
    this.dealing.add(id);
    return this.tapped(hub, () => hub.dismissTask(id), id, () => (this.dealing.delete(id), need()));
  }

  private async tapped(hub: Hub, send: () => Promise<unknown>, id: string, restore: () => void): Promise<string | null> {
    try {
      await send();
      void this.syncDen(hub)
        .catch(() => undefined)
        .finally(() => this.dealing.delete(id));
      return null;
    } catch (error) {
      restore();
      await this.syncDen(hub).catch(() => undefined);
      return error instanceof HubError ? error.message : "The hub did not take the answer.";
    }
  }

  // ---- reading aloud ----------------------------------------------------------------------

  private readsAloud(): boolean {
    try {
      return this.o.aloud.on();
    } catch {
      return false;
    }
  }

  private awaitAloud() {
    if (!this.readsAloud() || this.state.link === "refused") return;
    this.awaited = true;
    try {
      this.o.aloud.waiting(true);
    } catch {
      // the reply still comes, as text
    }
  }

  /** Lets the device rest once nothing of his is on its way. */
  private settleAloud() {
    if (!this.awaited || this.answering || this.posts.size || (this.state.link !== "refused" && this.store.outbox.some((l) => l.state === "queued"))) return;
    this.awaited = false;
    try {
      this.o.aloud.waiting(false);
    } catch {
      // it gives up by itself
    }
  }

  /** Hands a reply over to be read. It is on screen already, and whatever goes wrong here stays here. */
  private readAloud(reply: ChatReply, asked: number) {
    if (!reply.reply.trim() || Date.now() / 1000 - asked > ALOUD_S || !this.readsAloud()) return;
    try {
      this.o.aloud.say({ id: reply.id, text: reply.reply, persona: reply.persona ?? null, asked });
    } catch {
      // it is there to read
    }
  }

  /**
   * Sends what waits while the app is away: its timers stand still behind a dark screen, so the
   * device calls this every few seconds while a reply is to be read. In front the timers do it.
   */
  async nudge(): Promise<void> {
    const now = Date.now();
    if (!this.started || this.stopped || this.foreground || !this.store || !this.token || this.state.link === "refused" || this.flushing || now - this.nudging < 30_000) return;
    if (!this.store.outbox.some((l) => l.state === "queued")) return;
    this.nudging = now;
    try {
      const hub = await this.pick();
      if (!hub || this.foreground || this.stopped || this.flushing) return;
      this.hub = hub;
      if (this.flushTimer) clearTimeout(this.flushTimer);
      this.flushTimer = null;
      void this.flushOutbox();
    } finally {
      this.nudging = 0;
    }
  }

  /** A tap in a panel or a reply. */
  async act(act: Record<string, unknown>, section = MAIN, timeoutMs?: number): Promise<{ message: string; panel: Block[] | null } | { error: string }> {
    const hub = this.hub;
    if (!hub) return { error: "The hub has to be there for that." };
    try {
      return await hub.act(act, section, timeoutMs);
    } catch (error) {
      return { error: error instanceof HubError ? error.message : "That did nothing." };
    }
  }

  remember(key: string, value: unknown) {
    this.rooms.put(key, value);
    this.saveSoon();
  }

  private async held<T>(key: string, read: (hub: Hub) => Promise<T>): Promise<T | null> {
    const { hub, wipes } = this;
    const value = (hub && (await read(hub).catch(() => null))) ?? null;
    if (value == null || wipes !== this.wipes) return null;
    this.saveSoon();
    return this.rooms.put(key, value);
  }

  /** What he will remind you of, soonest first as the hub lists it. Null when no hub answers. */
  async reminders(): Promise<Reminder[] | null> {
    return this.held("reminders", (hub) => hub.reminders());
  }

  /** What he ate today, from the hub's meal log; null when the hub does not answer. */
  async eaten(): Promise<number | null> {
    return (await this.hub?.activity().catch(() => null))?.eaten_kcal ?? null;
  }

  /** The nearest flight still to leave. Undefined when no hub answers; a hub from before trips has none. */
  async nextTrip(): Promise<Trip | null | undefined> {
    const hub = this.hub;
    if (!hub) return undefined;
    try {
      const trip = await hub.nextTrip();
      this.remember("trip", { trip });
      return trip;
    } catch (error) {
      return error instanceof HubError && error.status === 404 ? null : undefined;
    }
  }

  async usage(days: number): Promise<unknown> {
    return this.held(`usage:${days}`, (hub) => hub.usage(days));
  }

  async setUsageLeft(service: string, value: number | null): Promise<boolean> {
    return (await this.hub?.setUsageLeft(service, value).then(() => true, () => false)) ?? false;
  }

  async checkUsage(service: string): Promise<boolean> {
    return (await this.hub?.checkUsage(service).then(() => true, () => false)) ?? false;
  }

  /** What his plain words meant, or null when no hub answered in time. */
  async resolve(kind: string, text: string, signal?: AbortSignal): Promise<Resolved | null> {
    return (await this.hub?.resolve(kind, text, signal).catch(() => null)) ?? null;
  }

  /** Every saved plain name of a hook, or null when no hub answered. */
  async hookNames(pkg?: string): Promise<Record<string, Record<string, string>> | null> {
    return (await this.hub?.hookNames(pkg).catch(() => null)) ?? null;
  }

  /** Names an app's unnamed hooks on the hub and answers all its names, or null when that failed. */
  async nameHooks(body: HookNaming): Promise<Record<string, string> | null> {
    return (await this.hub?.nameHooks(body).catch(() => null)) ?? null;
  }

  /** The recipes saved from hook rows, or null when no hub answered. */
  async hookRecipes(pkg?: string): Promise<HookRecipe[] | null> {
    return (await this.hub?.hookRecipes(pkg).catch(() => null)) ?? null;
  }

  /** The saved recipe's name, or null when the hub refused or did not answer. */
  async addHookRecipe(body: HookRecipeBody): Promise<string | null> {
    return (await this.hub?.addHookRecipe(body).catch(() => null)) ?? null;
  }

  async removeHookRecipe(name: string): Promise<boolean> {
    if (!this.hub) return false;
    return this.hub.removeHookRecipe(name).then(() => true, (e) => e instanceof HubError && e.status === 404);
  }

  async panel(section: string): Promise<Block[] | null> {
    return this.held(`panel:${section}`, (hub) => hub.panel(section));
  }

  /** Questions that no longer wait, newest first: answered, expired, withdrawn or replaced. Null offline. */
  async settled(): Promise<Question[] | null> {
    return this.held("settled", async (hub) => (await hub.questions(["answered", "expired", "cancelled", "superseded"])).filter((q) => !String(q.conv ?? "").startsWith("web-")));
  }

  /** His standing approvals, newest first, or null while no hub answers. */
  async rules(): Promise<ApprovalRule[] | null> {
    return this.held("rules", (hub) => hub.rules());
  }

  /** Revokes a standing approval. Null when it went, else why not. */
  async revokeRule(id: number): Promise<string | null> {
    const hub = this.hub;
    if (!hub) return "The hub has to be there for that.";
    try {
      await hub.revokeRule(id);
      return null;
    } catch (error) {
      return error instanceof HubError ? error.message : "That did nothing.";
    }
  }

  /** What he remembers, newest first, or null while no hub answers. */
  async facts(q = ""): Promise<Fact[] | null> {
    return (await this.hub?.facts(q).catch(() => null)) ?? null;
  }

  /** The last memory page the hub sent with no search, so the page draws at once when opened again. */
  get memoryShown(): MemoryPage | null {
    return this.rooms.get("memory") as MemoryPage | null;
  }

  /** His memory by stage, searched on the hub. Null while no hub answers. */
  async memory(q = ""): Promise<MemoryPage | null> {
    if (!q) return this.held("memory", (hub) => hub.memory(q));
    return (await this.hub?.memory(q).catch(() => null)) ?? null;
  }

  /** One fact with the lines it came from; "gone" when the hub has no such fact, null when it did not answer. */
  async fact(id: number): Promise<{ fact: FactDetail; reasons: Reason[] } | "gone" | null> {
    const hub = this.hub;
    if (!hub) return null;
    try {
      return await hub.fact(id);
    } catch (error) {
      return error instanceof HubError && error.status === 404 ? "gone" : null;
    }
  }

  /** Changes one fact on the hub: new words, let go with a reason, brought back or confirmed. */
  async changeFact(id: number, change: { edit: string } | { forget: string } | { restore: true } | { confirm: true }): Promise<MemoryFact | { error: string }> {
    const hub = this.hub;
    if (!hub) return { error: "The hub has to be there for that." };
    try {
      if ("edit" in change) return await hub.editFact(id, change.edit);
      if ("forget" in change) return await hub.forgetFact(id, change.forget);
      if ("restore" in change) return await hub.restoreFact(id);
      return await hub.confirmFact(id);
    } catch (error) {
      return { error: error instanceof HubError ? error.message : "That did nothing." };
    } finally {
      this.set({ memoryTick: this.state.memoryTick + 1 });
    }
  }

  /** Everything he knows as Markdown, made by the hub. Null while no hub answers. */
  async exportMemory(): Promise<MemoryExport | null> {
    return (await this.hub?.exportMemory().catch(() => null)) ?? null;
  }

  /** Fetches older pages of a section until message `id` is held. False when it never turns up. */
  async reach(section: string, id: number, pages = 30): Promise<boolean> {
    await this.opened;
    await this.store.rest().catch(() => undefined);
    for (let i = 0; i < pages; i++) {
      const oldest = this.store.oldest(section);
      if (oldest != null && oldest <= id) return this.store.messages(section).some((m) => m.id === id);
      if (!(await this.older(section))) return false;
    }
    return false;
  }

  /** Puts a finished card away. */
  seen(taskId: string) {
    const task = this.store?.tasks.find((t) => t.id === taskId);
    if (!task) return;
    this.store.patchTask({ ...task, seen_at: Date.now() / 1000 });
    this.noteDen((read) => read.tasks.add(taskId));
    this.set({ tasks: this.store.tasks });
    void this.hub?.taskSeen(taskId).catch(() => undefined);
    this.saveSoon();
  }

  /** Fetches the page of messages before the oldest one held. False when there are none. */
  async older(section = MAIN): Promise<boolean> {
    await this.opened;
    await this.store.rest().catch(() => undefined);
    const hub = this.hub;
    const oldest = this.store.oldest(section);
    if (!hub || oldest == null) return false;
    try {
      const page = await hub.messages(section, { before: oldest, limit: 100 });
      if (!this.store.addMessages(section, page)) return false;
      this.show(section);
      return true;
    } catch {
      return false;
    }
  }

  /** What the hub sees on a stored food photo. Rejects with the hub's reason when it sees nothing. */
  async mealPhoto(file: string): Promise<unknown> {
    if (!this.hub) throw new HubError(0, "no hub answers");
    return this.hub.mealPhoto(file);
  }

  /** The food log by day, or null while no hub answers. */
  async mealDays(since: string, until: string, more?: { detail?: string; average?: string }): Promise<unknown> {
    return (await this.hub?.mealDays(since, until, more).catch(() => null)) ?? null;
  }

  /** One daily target and the foods behind it, or null while no hub answers. */
  async mealGoal(key: string, since: string, until: string): Promise<unknown> {
    return (await this.hub?.mealGoal(key, since, until).catch(() => null)) ?? null;
  }

  /** The training log by day, or null while no hub answers. */
  async workoutDays(since: string, until: string): Promise<unknown> {
    return (await this.hub?.workoutDays(since, until).catch(() => null)) ?? null;
  }

  /** How the meal log and Health Connect stand. Rejects while no hub answers. */
  async mealSync(): Promise<unknown> {
    if (!this.hub) throw new HubError(0, "no hub answers");
    return this.hub.mealSync();
  }

  // ---- files ------------------------------------------------------------------------------

  /** Copies something he picked into the app's own storage and answers the copy's name. */
  async keep(name: string, from: Source): Promise<string> {
    const local = shelfName(name);
    await this.o.vault.out.put(local, from);
    return local;
  }

  /** Deletes a copy, unless a line that waits still needs it. */
  letGo(local: string): void {
    const needs = (l: Outgoing) => l.files?.some((f) => f.local === local);
    if ([...(this.store?.outbox ?? []), ...(this.store?.handed ?? [])].some(needs) || [...this.posts.values()].some((p) => !p.gone && needs(p.line))) return;
    this.uploads.get(local)?.abort.abort();
    for (const [id, held] of this.copies) if (held === local) this.copies.delete(id);
    void this.o.vault.out.remove(local).catch(() => undefined);
  }

  /** Deletes the copies nothing names, left behind when the app was closed in the middle of something. */
  async sweep(named: string[]): Promise<void> {
    await this.opened;
    const old = Date.now() / 1000 - LEFT_S;
    const keep = new Set([...named, ...[...this.store.outbox, ...this.store.handed].flatMap((l) => l.files?.map((f) => f.local) ?? [])]);
    for (const f of await this.o.vault.out.list()) if (f.at < old && !keep.has(f.name)) await this.o.vault.out.remove(f.name);
  }

  /** Puts a kept copy on the hub. Asked twice, the file still goes up once. */
  async uploadKept(local: string, name: string, type: string): Promise<Attached> {
    const hub = this.hub;
    if (!hub || !this.token) throw new HubError(0, "no hub answers");
    const going = this.uploads.get(local);
    if (going?.hub.base === hub.base) return going.done;
    going?.abort.abort();
    const abort = new AbortController();
    const done = (async () => {
      const bytes = await this.o.vault.out.read(local);
      if (!bytes) throw new HubError(404, S.outbox.fileGone);
      const kept = await hub.upload(name, type, bytes, abort.signal);
      this.copies.set(kept.id, local);
      return kept;
    })();
    const upload = { hub, abort, done };
    this.uploads.set(local, upload);
    const over = () => void (this.uploads.get(local) === upload && this.uploads.delete(local));
    done.then(over, over);
    return done;
  }

  /** Where a picture is on this device: the copy he attached, or the one kept from the hub. Null when neither is here. */
  kept(id: string | null, local?: string): string | null {
    const { out, seen } = this.o.vault;
    const copy = local ?? (id ? this.copies.get(id) : undefined);
    return (copy ? out.uri(copy) : null) ?? (id && seen ? seen.uri(id) : null);
  }

  /** The bytes of a copy he attached, for a browser, which cannot draw it from where it is. */
  copy(local: string): Promise<BodyInit | null> {
    return this.o.vault.out.read(local);
  }

  /** Keeps a picture from the hub on this device. False when it could not. */
  async keepPicture(id: string): Promise<boolean> {
    const { seen } = this.o.vault;
    if (!seen) return false;
    if (seen.uri(id)) return true;
    const hub = this.hub;
    const wipes = this.wipes;
    if (!hub || !this.token || hub.standby || Date.now() - (this.denied.get(id) ?? 0) < DENIED_MS) return false;
    let going = this.fetching.get(id);
    if (!going) {
      const { uri, headers } = hub.file(id);
      going = seen
        .put(id, { url: uri, headers })
        .then(() => trim(seen))
        .catch(() => void this.denied.set(id, Date.now()))
        .finally(() => this.fetching.delete(id));
      this.fetching.set(id, going);
    }
    await going;
    if (!seen.uri(id)) return false;
    // Unpaired while it came down: nothing of his stays.
    if (wipes !== this.wipes) {
      await seen.remove(id);
      return false;
    }
    this.set({});
    return true;
  }

  /** Fetches the newest pictures of the conversations before he looks at them, so they are here offline too. */
  private async keepAhead(hub: Hub) {
    const { seen } = this.o.vault;
    if (!seen || this.ahead || hub.standby) return;
    this.ahead = true;
    try {
      const newest = this.state.sections.filter(visible).flatMap((s) => this.store.messages(s.id).slice(-200));
      for (const id of picturesOf(newest).slice(0, AHEAD)) {
        if (this.hub?.base !== hub.base || !this.foreground || this.stopped) return;
        await this.keepPicture(id);
      }
    } finally {
      this.ahead = false;
    }
  }

  /** The hub has a line for good: its copies go, its pictures stay as the conversation's. */
  private async delivered(line: Outgoing) {
    const { out, seen } = this.o.vault;
    const wipes = this.wipes;
    for (const f of line.files ?? []) {
      if (!f.local) continue;
      const from = out.uri(f.local);
      if (seen && from && f.id && isPicture(f)) await seen.put(f.id, { uri: from }).then(() => trim(seen)).catch(() => undefined);
      if (seen && f.id && wipes !== this.wipes) await seen.remove(f.id).catch(() => undefined);
      this.letGo(f.local);
    }
    if (line.files?.some((f) => f.local)) this.set({});
  }

  /** Stores a file he attached on the hub. Rejects while no hub answers. */
  async upload(name: string, type: string, bytes: BodyInit): Promise<Attached> {
    if (!this.hub || !this.token) throw new HubError(0, "no hub answers");
    return this.hub.upload(name, type, bytes);
  }

  async furigana(texts: string[]): Promise<[string, string][][] | null> {
    if (!this.hub || !this.token) throw new HubError(0, "no hub answers");
    return this.hub.furigana(texts);
  }

  /** The practice session as the hub has it, or null while no hub answers. */
  async practice(): Promise<unknown> {
    return this.token ? this.held("practice", (hub) => hub.practice()) : null;
  }

  /** His words by colour as the hub has them, or null while no hub answers. */
  async practiceWords(): Promise<unknown> {
    return this.token ? this.held("practice-words", (hub) => hub.practiceWords()) : null;
  }

  /** What the coach says to begin, or null when no hub took it. */
  async startPractice(persona?: string | null): Promise<{ reply: string; persona: string | null } | null> {
    if (!this.hub || !this.token) return null;
    return this.hub.startPractice(persona).catch(() => null);
  }

  async stopPractice(): Promise<boolean> {
    if (!this.hub || !this.token) return false;
    return this.hub.stopPractice().then(() => true, () => false);
  }

  /** The coach's answer to a line, "chat" in other when it is not practice and belongs in the conversation, or null when no hub took it. */
  async answerPractice(text: string, item: string, spoken?: Spoken | null): Promise<{ other: boolean; reply: string; persona: string | null } | null> {
    if (!this.hub || !this.token) return null;
    return this.hub.answerPractice(text, item, newClientId(this.o.source), this.o.source, spoken).catch(() => null);
  }

  /** The words of each Japanese text, or null while no hub can cut them. */
  async japaneseWords(texts: string[]): Promise<unknown[] | null> {
    if (!this.hub || !this.token) throw new HubError(0, "no hub answers");
    return this.hub.japaneseWords(texts);
  }

  /** What the hub knows of one word, or null when it cannot say. */
  async japaneseWord(surface: string, reading: string, lemma: string): Promise<unknown> {
    if (!this.hub || !this.token) return null;
    return this.hub.japaneseWord(surface, reading, lemma).catch(() => null);
  }

  /** The practice settings, or null while no hub answers. */
  async practiceSettings(): Promise<unknown> {
    return this.token ? this.held("practice-settings", (hub) => hub.practiceSettings()) : null;
  }

  /** Changes practice settings; all of them as the hub now has them, or null when no hub took it. */
  async setPracticeSettings(change: Record<string, unknown>): Promise<unknown> {
    if (!this.hub || !this.token) return null;
    const out = await this.hub.setPracticeSettings(change).catch(() => null);
    // The hub says nothing of a settings change unless it starts or ends a session, so every room that shows practice reads it
    // again from here: a new language changes the room's title, its questions and its words.
    if (out) this.set({ practiceTick: this.state.practiceTick + 1 });
    return out;
  }

  /** Whether the hub put the word into practice. */
  async addPracticeWord(word: string, reading: string, meaning: string): Promise<boolean> {
    if (!this.hub || !this.token) return false;
    return this.hub.addPracticeWord(word, reading, meaning).catch(() => false);
  }

  /** The model reading or his own try of a practice line as a wav, or null when the hub has none. */
  async practiceClip(which: "model" | "take", key: string, mora?: number): Promise<ArrayBuffer | null> {
    if (!this.hub || !this.token) return null;
    return this.hub.practiceClip(which, key, mora).catch(() => null);
  }

  /** A line said in a persona's voice as a wav, or null when no voice answers. */
  async speech(text: string, persona: string | null): Promise<ArrayBuffer | null> {
    if (!this.hub || !this.token) return null;
    return this.hub.speech(text, persona).catch(() => null);
  }

  /** What a recording of his voice says, or null when it could not be heard. */
  async transcribe(wav: ArrayBuffer): Promise<string | null> {
    if (!this.hub || !this.token) return null;
    return this.hub.transcribe(wav).catch(() => null);
  }

  async setting(key: string): Promise<string | null | undefined> {
    const hub = this.hub;
    if (!hub || !this.token) return undefined;
    return hub.setting(key).catch(() => undefined);
  }

  async setSetting(key: string, value: string): Promise<boolean> {
    const hub = this.hub;
    if (!hub || !this.token) return false;
    return hub.setSetting(key, value).then(() => true, () => false);
  }

  /** What the room camera is doing, or null while no hub answers. */
  async camera(): Promise<CameraStatus | null> {
    return (await this.hub?.camera().catch(() => null)) ?? null;
  }

  /** Turns the room camera on or off; its status after, or null while no hub answers. */
  async cameraPower(on: boolean): Promise<CameraStatus | null> {
    return (await this.hub?.cameraPower(on).catch(() => null)) ?? null;
  }

  /** Where the camera's live stream is read, with the token header, or null unpaired. */
  cameraStream(): { uri: string; headers: Record<string, string> } | null {
    return this.hub && this.token ? this.hub.cameraStream() : null;
  }

  /** Takes a page of Diablo's browser into his hands. Throws what the hub said when it could not. */
  async webTake(conv: string, width: number, height: number): Promise<WebView> {
    if (!this.hub) throw new Error(S.webPage.lost);
    return this.hub.webTake(conv, width, height);
  }

  async webTouch(conv: string, hold: string, touch: WebTouch): Promise<WebView> {
    if (!this.hub) throw new Error(S.webPage.lost);
    return this.hub.webTouch(conv, hold, touch);
  }

  async webDone(conv: string, hold: string): Promise<void> {
    await this.hub?.webDone(conv, hold);
  }

  webStream(conv: string, hold: string): { uri: string; headers: Record<string, string> } | null {
    return this.hub && this.token ? this.hub.webStream(conv, hold) : null;
  }

  async sayInTalk(id: string, text: string, clientId = newClientId("say")): Promise<Failed | null> {
    return this.inTalk((hub) => hub.sayInTalk(id, text, clientId));
  }

  async endTalk(id: string): Promise<Failed | null> {
    return this.inTalk((hub) => hub.endTalk(id));
  }

  private async inTalk(work: (hub: Hub) => Promise<void>): Promise<Failed | null> {
    const { hub, pairings } = this;
    if (!hub) return { error: S.talking.away, status: 0 };
    try {
      await work(hub);
      return null;
    } catch (error) {
      const status = error instanceof HubError ? error.status : 0;
      return { error: status && error instanceof Error ? error.message : S.talking.away, status };
    } finally {
      if (this.hub && this.pairings === pairings) void this.talks.load(this.hub);
    }
  }

  /** Where a stored file lives, with the token header, or null unpaired. */
  file(id: string): { uri: string; headers: Record<string, string> } | null {
    return this.hub?.file(id) ?? null;
  }

  /** The newest build of the app, from the hub that answers. Null when no hub answers. */
  async appRelease(): Promise<{ release: AppRelease | null } | null> {
    const hub = this.hub;
    if (!hub || !this.token) return null;
    try {
      return { release: await hub.appRelease() };
    } catch (error) {
      // A hub from before app releases has no such route: it has nothing to offer, it is not away.
      return error instanceof HubError && error.status === 404 ? { release: null } : null;
    }
  }

  /** Reads Claude's sign-in from the hub again. */
  async refreshClaude(): Promise<void> {
    if (this.hub) await this.syncClaude(this.hub);
  }

  /** Starts a sign-in for Claude on the hub: the page to open, or why not. */
  async claudeLogin(): Promise<{ url: string } | Failed> {
    const hub = this.hub;
    if (!hub) return { error: "no hub answers", status: 0 };
    try {
      const url = await hub.claudeLogin();
      if (!/^https:\/\//.test(url)) return { error: "the hub sent no sign-in page", status: 502 };
      return { url };
    } catch (error) {
      return failed(error);
    }
  }

  /** Hands the hub the code from the sign-in page. Claude's sign-in as it stands after, or why not. */
  async claudeCode(code: string): Promise<ClaudeAuth | Failed> {
    const hub = this.hub;
    if (!hub) return { error: "no hub answers", status: 0 };
    try {
      const auth = await hub.claudeCode(code.trim());
      this.set({ claude: auth });
      return auth;
    } catch (error) {
      return failed(error);
    }
  }

  /** Where the hub serves the APK of the release with `tag`. */
  apk(tag: string): { uri: string; headers: Record<string, string> } | null {
    return this.hub && this.token ? this.hub.apk(tag) : null;
  }

  // ---- pairing --------------------------------------------------------------------------

  /**
   * A tapped pairing link, a scanned code or typed letters. `opened` says the app was opened by
   * the link: Android hands the same link back when it brings the app up again, and a paired
   * app leaves a link the hub already answered alone.
   */
  async pairFrom(raw: string, opened = false): Promise<void> {
    await this.opened;
    const link = readPairing(raw);
    if (opened && link && this.token && this.store.triedLink(linkKey(link.code, link.host))) {
      if (this.state.pairing.error) this.set({ pairing: { ...this.state.pairing, error: null } });
      return;
    }
    if (!link) {
      this.set({ pairing: { working: false, error: "That is not a pairing code. It looks like ABCD-EFGH.", confirm: null } });
      return;
    }
    const known = this.hubs();
    if (link.host && !known.includes(link.host) && (opened || known.length)) {
      this.set({ pairing: { working: false, error: null, confirm: link as { host: string; code: string } } });
      return;
    }
    await this.pair(link.code, link.host);
  }

  /** His answer to pairing with a hub the app did not know. */
  async confirmHost(yes: boolean): Promise<void> {
    const confirm = this.state.pairing.confirm;
    if (!confirm) return;
    if (!yes) {
      this.set({ pairing: { working: false, error: null, confirm: null } });
      return;
    }
    await this.pair(confirm.code, confirm.host);
  }

  private async pair(code: string, host: string | null): Promise<void> {
    if (this.state.pairing.working) return;
    const bases = host ? [host] : this.hubs();
    if (!bases.length) {
      this.set({ pairing: { working: false, error: "This phone doesn't know your hub yet. Paste the whole pairing link instead.", confirm: null } });
      return;
    }
    this.set({ pairing: { working: true, error: null, confirm: null } });
    let why = "No hub answered. Is Tailscale on?";
    for (const base of bases) {
      let paired;
      try {
        paired = await new Hub(base, this.hubs().includes(base) ? this.token : null, this.o.fetch).pair(code, this.o.deviceName);
      } catch (error) {
        const status = error instanceof HubError ? error.status : 0;
        if (status === 403) {
          why = "The hub does not know that code. A code lasts ten minutes and works once.";
          if (host) {
            this.store.addTriedLink(linkKey(code, host));
            void this.store.save();
          }
          break;
        }
        if (status === 429) {
          why = "Too many wrong codes. Wait ten minutes, then ask for a new one.";
          break;
        }
        if (status !== 0 && status !== 503) why = (error as Error).message;
        continue;
      }
      const before = this.store.device;
      const oldToken = this.token;
      await this.o.secrets.set(paired.token);
      this.restartSends();
      this.stopStream();
      this.hub = null;
      const cleared = before && before.hub !== base ? this.forget(false) : null;
      this.store.setHubs(this.o.learnHubs ? hubList(paired.hubs) : this.o.hubs.includes(base) ? [] : [base]);
      this.hubsFrom = null;
      this.pairings += 1;
      this.token = paired.token;
      const device: Device = { id: paired.device.id, name: paired.device.name, hub: base };
      this.store.setDevice(device);
      this.store.addTriedLink(linkKey(code, host));
      this.set({ device, hubs: this.hubs(), link: "starting" });
      await cleared;
      await this.store.save();
      // The old pairing goes, so the hub keeps one device per phone.
      if (before && oldToken && before.id !== device.id) void new Hub(before.hub, oldToken, this.o.fetch).revokeDevice(before.id).catch(() => undefined);
      this.set({ pairing: { working: false, error: null, confirm: null } });
      this.showAll();
      this.kick();
      return;
    }
    this.set({ pairing: { working: false, error: why, confirm: null } });
  }

  /** Locks this device out on the hub and forgets its token. False when the hub did not hear it. */
  async unpair(): Promise<boolean> {
    await this.opened;
    const device = this.store.device;
    let heard = false;
    if (device && this.token) {
      heard = await new Hub(device.hub, this.token, this.o.fetch)
        .revokeDevice(device.id)
        .then(() => true)
        .catch(() => false);
    }
    await this.o.secrets.set(null);
    this.token = null;
    this.wipe();
    if (device && this.o.learnHubs) this.store.setHubs(unique([...this.store.hubs, device.hub]));
    this.pairings += 1;
    await this.store.forgetAll();
    await this.forget(true);
    this.set({ device: null, hubs: this.hubs(), link: "unpaired", answered: [] });
    this.tellLater();
    if (this.awaited) {
      this.awaited = false;
      this.o.aloud.waiting(false);
    }
    return heard;
  }

  /** Called when everything he wrote here goes, so what he had not sent yet goes too. */
  onForget: (() => void) | null = null;

  /** Lets go of the hub: from here on nothing it still has to answer is taken in. */
  private wipe() {
    this.wipes += 1;
    this.hub = null;
    for (const p of this.posts.values()) p.gone = true;
    this.restartSends();
    this.stopStream();
    this.talks.clear();
    this.written.clear();
    this.wordy.clear();
    for (const id of [...this.newestAt.keys()]) this.forgetTurn(id);
    this.replyKeys.clear();
    this.dealing.clear();
    this.pulls.clear();
    this.fetching.clear();
    this.denied.clear();
    this.reads = null;
  }

  /** Takes what the hub sent off this device: the conversations, what needs him and the pictures. */
  private async forget(his: boolean) {
    const { handed } = this.store;
    this.wipe();
    this.store.forgetHub();
    for (const f of handed.flatMap((l) => l.files ?? [])) if (f.local) this.letGo(f.local);
    this.set({ sections: [], questions: [], tasks: [], needs: null, turns: {}, busy: [], sending: null, claude: null, practiceLive: null });
    this.showAll();
    const cleared = this.rooms.clear().catch(() => undefined);
    for (const fn of [...this.wiped]) fn();
    await cleared;
    await this.store.save();
    await empty(this.o.vault.seen).catch(() => undefined);
    if (!his) return;
    this.copies.clear();
    await empty(this.o.vault.out).catch(() => undefined);
    this.onForget?.();
  }

  /** The hub stopped knowing this device: what it sent goes from here, and what he has not sent waits for a new pairing. */
  private refuse(hub: Hub) {
    this.stopStream();
    this.talks.clear();
    if (!hub.standby && this.state.link !== "refused") void this.forget(false);
  }

  // ---- rounds ---------------------------------------------------------------------------

  private hubs(): string[] {
    const paired = this.store?.device ? [this.store.device.hub] : [];
    return unique([...(this.store?.hubs ?? []), ...paired, ...this.o.hubs]);
  }

  private async round() {
    this.running = true;
    if (Date.now() - this.ticked > FROZEN_MS) this.fallBehind();
    this.ticked = Date.now();
    try {
      await this.sync();
    } catch {
      // the next round tries again
    } finally {
      this.running = false;
    }
    if (this.again) {
      this.again = false;
      this.kick();
      return;
    }
    if (this.stopped || !this.foreground) return;
    this.timer = setTimeout(() => this.kick(), this.state.link === "online" ? (this.stream ? this.o.slackMs : this.o.pollMs) : this.o.retryMs);
  }

  /** Says later whether the app paired, unpaired or forgot its hub since now. */
  private staleness(): () => boolean {
    const { wipes, pairings } = this;
    return () => wipes !== this.wipes || pairings !== this.pairings;
  }

  /** The first hub that answers, in order. */
  private async pick(): Promise<Hub | null> {
    const bases = this.hubs();
    const stale = this.staleness();
    const { wipes } = this;
    for (let i = 0; i < bases.length; i++) {
      const hub = new Hub(bases[i], this.token, this.o.fetch, undefined, () => wipes === this.wipes);
      try {
        await hub.ping();
        return stale() ? null : hub;
      } catch (error) {
        if (stale()) return null;
        if (!this.o.learnHubs || !(error instanceof HubError) || error.status !== 503 || bases[i] !== this.store.device?.hub) continue;
        const primary = hubUrl((await hub.standbyStatus().catch(() => null))?.primary);
        if (primary && !bases.includes(primary)) bases.push(primary);
      }
    }
    return null;
  }

  private watch(change: (w: HubWatch) => HubWatch) {
    const next = change(this.state.hubWatch);
    if (next === this.state.hubWatch) return;
    this.set({ hubWatch: next });
    void this.o.disk.write(WATCH_KEY, JSON.stringify(next)).catch(() => undefined);
  }

  /** The hub's load at most every LOAD_EVERY_MS, and at once after it was away. */
  private async syncLoad(hub: Hub, fresh: boolean) {
    const last = this.state.hubWatch.checkedAt;
    if (!fresh && last != null && Date.now() - last < LOAD_EVERY_MS) return;
    try {
      const snapshot = await hub.load();
      if (this.hub === hub) this.watch((w) => loaded(w, snapshot, Date.now()));
    } catch {
      // an older hub has no load; the next round asks again
    }
  }

  private async sync() {
    if (!this.hubs().length) {
      this.dropInflight();
      this.hub = null;
      this.stopStream();
      this.set({ link: "unpaired", hub: null });
      return;
    }
    const away = this.away;
    const stale = this.staleness();
    const [hub] = await Promise.all([this.pick(), this.store.rest().catch(() => undefined)]);
    if (stale()) return;
    if (!hub) {
      this.dropInflight();
      this.hub = null;
      this.stopStream();
      this.watch((w) => missed(w, Date.now()));
      this.set({ link: "offline", hub: null });
      return;
    }
    const back = this.state.hubWatch.downSince != null;
    this.watch((w) => reached(w, Date.now()));
    if (!this.token) {
      this.hub = null;
      this.set({ link: "unpaired", hub: hub.base });
      return;
    }
    if (this.hub?.base !== hub.base) this.stopStream();
    this.hub = hub;
    try {
      await Promise.all([this.syncSections(hub), this.syncReads(hub)]);
      void this.flushOutbox();
      this.listen(hub);
      const den = this.syncDen(hub);
      den.catch(() => undefined);
      await Promise.all(
        this.state.sections.filter(visible).map((s) =>
          this.pullNow(hub, s.id, true).catch((error) => {
            // One section the hub cannot give, a deleted one say, is that section's problem. Only
            // a refusal or a silent hub is the link's.
            const status = error instanceof HubError ? error.status : 0;
            if (status === 0 || status === 401 || status === 403) throw error;
          }),
        ),
      );
      await this.askHanded(hub);
      if (away === this.away) this.behind = false;
      this.shareSoon();
      await den;
      if (stale()) return;
      void this.syncClaude(hub);
      void this.learnHubs(hub);
      if (this.token) void this.syncLoad(hub, back);
      this.set({ link: "online", hub: hub.base, pairing: this.state.pairing.error ? { ...this.state.pairing, error: null } : this.state.pairing });
      this.listen(hub);
      void this.talks.load(hub);
      void this.keepAhead(hub);
    } catch (error) {
      if (stale()) return;
      const status = error instanceof HubError ? error.status : 0;
      if (status === 401 || status === 403) this.refuse(hub);
      else this.stopStream();
      this.set({ link: status === 401 || status === 403 ? "refused" : "offline", hub: status === 401 || status === 403 ? hub.base : null });
      this.settleAloud();
      if (status !== 401 && status !== 403) this.hub = null;
    } finally {
      this.saveSoon();
    }
  }

  private async syncSections(hub: Hub) {
    const list = await hub.sections();
    if (!list.length) return;
    this.store.setSections(list);
    this.set({ sections: keep(this.state.sections, this.store.sections) });
  }

  /** What the stream or he changed while the lists were on their way is newer than the lists, and stays. */
  private async syncDen(hub: Hub): Promise<void> {
    const since: DenRead = { questions: new Set(), tasks: new Set(), dealt: new Set(), needs: false, busy: false };
    const turn = ++this.denAsked;
    this.denReads.add(since);
    let read;
    try {
      read = await Promise.all([hub.questions(), hub.tasks(), hub.busy(), hub.needs()]);
    } finally {
      this.denReads.delete(since);
    }
    if (turn < this.denTaken) return;
    this.denTaken = turn;
    const [questions, tasks, busy, needs] = read;
    this.store.setQuestions(newer(questions, this.store.questions, since.questions));
    this.store.setTasks(newer(tasks, this.store.tasks, since.tasks));
    if (!since.needs) this.store.setNeeds(needs && since.dealt.size ? needs.filter((n) => !since.dealt.has(n.id)) : needs);
    const s = this.state;
    this.set({
      questions: keep(s.questions, this.store.questions.filter((q) => answerable(q) && !since.dealt.has(q.id))),
      tasks: keep(s.tasks, this.store.tasks),
      busy: since.busy ? s.busy : keep(s.busy, busy),
      needs: keep(s.needs, this.store.needs),
    });
  }

  private noteDen(change: (read: DenRead) => void) {
    this.denReads.forEach(change);
  }

  private takeNeeds(needs: Need[] | null) {
    this.store.setNeeds(needs);
    this.set({ needs });
    this.saveSoon();
  }

  private unneed(id: string): () => void {
    const gone = this.state.needs?.find((n) => n.id === id);
    const { wipes } = this;
    this.noteDen((read) => read.dealt.add(id));
    if (gone) this.takeNeeds(this.state.needs!.filter((n) => n.id !== id));
    return () => {
      this.noteDen((read) => read.dealt.delete(id));
      if (gone && wipes === this.wipes && this.state.needs && !this.state.needs.some((n) => n.id === id)) this.takeNeeds([...this.state.needs, gone]);
    };
  }

  private async learnHubs(hub: Hub) {
    if (!this.o.learnHubs || this.hubsFrom === hub.base) return;
    this.hubsFrom = hub.base;
    const pairing = this.pairings;
    const named = await hub.whoami().then((me) => hubList(me.hubs), () => null);
    if (pairing !== this.pairings) return;
    if (named === null || this.hub?.base !== hub.base) {
      if (this.hubsFrom === hub.base) this.hubsFrom = null;
      return;
    }
    const hubs = unique([...named, ...this.store.hubs]);
    if (hubs.join(" ") === this.store.hubs.join(" ")) return;
    this.store.setHubs(hubs);
    this.saveSoon();
    this.set({ hubs: this.hubs() });
  }

  /** A hub from before Claude's sign-in has no such route: there is nothing to show. */
  private async syncClaude(hub: Hub) {
    try {
      const claude = await hub.claudeAuth();
      if (this.hub === hub) this.set({ claude: keep(this.state.claude, claude) });
    } catch (error) {
      if (error instanceof HubError && error.status === 404 && this.hub === hub) this.set({ claude: null });
    }
  }

  private pull(hub: Hub, section: string, id?: number): Promise<void> {
    const key = `${hub.base} ${section}`;
    const going = this.pulls.get(key);
    if (!going) return this.pullNow(hub, section);
    going.wanted = id == null || !going.wanted ? null : [...going.wanted, id];
    return (going.next ??= going.now
      .catch(() => undefined)
      .then(() => {
        if (!going.wanted?.every((m) => this.pulled(section, m))) return this.pullNow(hub, section);
        if (this.pulls.get(key) === going) this.pulls.delete(key);
      }));
  }

  private pullNow(hub: Hub, section: string, voices = false): Promise<void> {
    const key = `${hub.base} ${section}`;
    const entry = { now: this.fetchPast(hub, section, voices), next: null as Promise<void> | null, wanted: [] as number[] | null };
    this.pulls.set(key, entry);
    const over = () => void (this.pulls.get(key) === entry && !entry.next && this.pulls.delete(key));
    entry.now.then(over, over);
    return entry.now;
  }

  /** Whether the hub's own copy came. The one made from the answer to his line has no persona, steps or notes. */
  private pulled(section: string, id: number): boolean {
    return id <= (this.store.cursor(section) ?? 0);
  }

  private wants(hub: Hub, section: string, id: unknown): Promise<void> {
    if (typeof id !== "number") return this.pull(hub, section);
    return this.pulled(section, id) ? Promise.resolve() : this.pull(hub, section, id);
  }

  /** Fetches a section past its cursor; the first pull takes the newest page. */
  private async fetchPast(hub: Hub, section: string, voices: boolean): Promise<void> {
    const held = this.store.cursor(section);
    const first = held == null;
    const unvoiced = voices ? this.unvoiced(section) : null;
    let cursor = held != null && unvoiced != null ? Math.min(held, unvoiced - 1) : held;
    let fresh = false;
    for (let page = 0; page < 10; page++) {
      const batch = await hub.messages(section, cursor == null ? { limit: 200 } : { after: cursor, limit: 200 });
      if (!batch.length) break;
      if (batch.some((m) => m.role === "assistant" && !this.store.has(section, m.id))) fresh = true;
      this.store.addMessages(section, batch);
      for (const [id, p] of this.posts) if (!this.store.outbox.some((l) => l.clientId === id)) p.taken();
      cursor = Math.max(...batch.map((m) => m.id));
      this.store.setCursor(section, Math.max(cursor, held ?? 0));
      if (batch.length < 200) break;
    }
    if (!this.store.marks[section]) this.mark(section, startAt(this.reads?.[section] ?? this.newest(section)));
    this.show(section);
    if (fresh && !first) this.speak();
    this.saveSoon();
  }

  /** The oldest of the latest replies with cues whose voice is not known here: it may have been said while the app was away. */
  private unvoiced(section: string): number | null {
    const since = Date.now() / 1000 - UNVOICED_S;
    const waiting = this.store.messages(section).slice(-UNVOICED_LINES).filter((m) => m.expressive && !m.voice && m.ts >= since);
    return waiting.length ? Math.min(...waiting.map((m) => m.id)) : null;
  }

  private async flushOutbox() {
    const hub = this.hub;
    if (this.flushing || !hub || !this.token) return;
    this.flushing = true;
    const run = this.flushRun;
    const mine = () => run === this.flushRun;
    try {
      const out = await flush(this.store, (line) => this.post(hub, line, mine), (line) => !mine() || this.holds(hub, line));
      if (!mine()) return;
      if (out === "wait") this.flushLater();
      else this.flushTries = 0;
      if (out === "unpaired") {
        this.refuse(hub);
        this.set({ link: "refused" });
        this.settleAloud();
      }
    } finally {
      if (mine()) {
        this.flushing = false;
        this.settleAloud();
      }
      this.tellLater();
      this.saveSoon();
    }
  }

  /** The standby takes no files, so a line with some waits for the Pi. */
  private holds(hub: Hub | null, line: Outgoing): boolean {
    return Boolean(hub?.standby && line.files?.length);
  }

  /**
   * Hands the hub one line: its files first, then the words that name them. Answers once the hub has
   * the line, which is long before the reply, so the next one can go; the reply lands by itself.
   */
  private async post(hub: Hub, line: Outgoing, mine: () => boolean): Promise<"taken" | Verdict> {
    const id = line.clientId;
    const waits = () => this.store.outbox.find((l) => l.clientId === id);
    const stop = async (error: unknown): Promise<"taken" | Verdict> => {
      const held = waits();
      if (!held) return "taken";
      const { means, why } = judge(error);
      if (means === "fail") {
        await this.store.markFailed(held, why);
        this.show(line.section);
      }
      return means;
    };
    try {
      await this.pack(line);
    } catch (error) {
      return mine() ? stop(error) : "wait";
    }
    const packed = waits();
    if (!packed) return "taken";
    if (!mine()) return "wait";
    const abort = new AbortController();
    const post: Post = { line: packed, abort, taken: () => undefined, gone: false };
    const taken = new Promise<"taken">((resolve) => (post.taken = () => resolve("taken")));
    this.posts.set(id, post);
    this.set({ sending: id });
    if (!this.state.turns[line.section]) this.setTurn(line.section, { state: "thinking", step: "", tool: "" });
    this.show(line.section);
    const answered = this.chat(hub, post).then(
      async (reply): Promise<"taken"> => {
        // What the hub already sent of this turn knows more than the line does, such as when it came.
        if (!post.gone) this.store.addMessages(line.section, turnMessages(post.line, reply).filter((m) => !this.store.has(line.section, m.id)));
        await this.store.drop(id);
        this.settle(post, "taken");
        if (!post.gone) {
          this.speak();
          this.readAloud(reply, this.resent.get(id) ?? line.created);
        }
        this.resent.delete(id);
        return "taken";
      },
      async (error): Promise<"taken" | Verdict> => {
        const { means, why } = judge(error);
        const had = !waits();
        if (means === "fail" && !post.gone) await this.store.markFailed(post.line, why);
        this.settle(post, had && means !== "fail" ? "taken" : means);
        if (means === "fail") this.resent.delete(id);
        return had ? "taken" : means;
      },
    );
    void this.askTaken(hub, post);
    return Promise.race([taken, answered]);
  }

  /**
   * The event stream says when the hub has stored a line, but it may be away just then, as it always is
   * with the app closed. So the hub is asked too, ever less often, until the line is there or answered.
   */
  private async askTaken(hub: Hub, post: Post): Promise<void> {
    const id = post.line.clientId;
    for (let wait = TAKEN_MS; ; wait = Math.min(wait * 2, TAKEN_MOST_MS)) {
      await sleep(wait);
      if (this.stopped || this.posts.get(id) !== post || !this.store.outbox.some((l) => l.clientId === id)) return;
      await this.pull(hub, post.line.section).catch(() => undefined);
    }
  }

  /**
   * Lines the hub took whose end was never heard here, because the app was closed or the connection broke.
   * The hub deletes a line whose turn failed, so one it no longer has comes back to him as not sent.
   */
  private async askHanded(hub: Hub): Promise<void> {
    const open = this.store.handed.filter((l) => !this.posts.has(l.clientId));
    if (!open.length || hub.standby) return;
    const busy = new Set((await hub.busy()).map((t) => t.conv));
    for (const line of open) {
      const own = this.store.messages(line.section).filter((m) => String(m.meta?.client_id) === line.clientId);
      const said = own.find((m) => m.role === "user");
      if (said && !own.some((m) => m.role === "assistant")) {
        if (busy.has(convOf(line.section))) continue;
        // A conversation deleted on the hub has nothing left to give back.
        const now = await hub.messages(line.section, { after: said.id - 1, limit: 200 }).catch((e) => {
          if (e instanceof HubError && e.status === 404) return null;
          throw e;
        });
        if (now && !now.some((m) => String(m.meta?.client_id) === line.clientId)) {
          await this.store.markFailed(line, S.outbox.notSent);
          this.show(line.section);
          continue;
        }
      }
      await this.store.drop(line.clientId);
      void this.delivered(line);
    }
  }

  /** Puts the files of a line on the hub that are not there yet. */
  private async pack(line: Outgoing, again = false): Promise<void> {
    let files = line.files ?? [];
    for (const f of files) {
      if (f.id && f.local) this.copies.set(f.id, f.local);
      if (f.id && !again) continue;
      if (!f.local) throw new HubError(404, S.outbox.fileGone);
      const kept = await this.uploadKept(f.local, f.name, f.media_type);
      files = files.map((x) => (x.local === f.local ? { ...kept, local: f.local } : x));
      await this.store.setFiles(line.clientId, files);
    }
  }

  /**
   * The send is dropped as soon as that hub is known to be gone (its stream died, no hub answered, or
   * a reconnect), even when the connection itself never says so; the client id makes sending it again safe.
   */
  private async chat(hub: Hub, post: Post): Promise<ChatReply> {
    const { abort } = post;
    const gone = new Promise<never>((_, reject) => abort.signal.addEventListener("abort", () => reject(new HubError(0, "the hub went away")), { once: true }));
    const send = () => {
      const l = post.line;
      return Promise.race([hub.chat(l.section, l.text, l.clientId, this.o.source, l.files?.map((f) => f.id), l.where, abort.signal, l.reply?.id, this.readsAloud(), l.agent), gone]);
    };
    try {
      return await send();
    } catch (error) {
      // The hub lets files go after a while, and another hub never had them: they go up again from the copies.
      const lost = error instanceof HubError && error.status === 404 && error.message.startsWith("no such file");
      if (!lost || post.gone || !post.line.files?.every((f) => f.local)) throw error;
      await Promise.race([this.pack(post.line, true), gone]);
      post.line = this.store.outbox.find((l) => l.clientId === post.line.clientId) ?? post.line;
      return send();
    }
  }

  private settle(post: Post, outcome: "taken" | Verdict) {
    const { line } = post;
    if (this.posts.get(line.clientId) === post) {
      this.posts.delete(line.clientId);
      this.set({ sending: [...this.posts.keys()].pop() ?? null });
      // A line that only has to wait may still be running on the hub: its turn stays until the stream says it ended.
      if (outcome !== "wait" && ![...this.posts.values()].some((p) => p.line.section === line.section)) this.setTurn(line.section, null);
      this.show(line.section);
      this.settleAloud();
    }
    if (outcome === "taken" && !post.gone && !this.store.handed.some((l) => l.clientId === line.clientId)) void this.delivered(line);
    this.tellLater();
    this.saveSoon();
  }

  /** Gives up on the send that is running, whatever it waits for, so the next one starts clean. */
  private restartSends() {
    this.flushRun += 1;
    this.flushing = false;
    this.dropInflight();
  }

  private dropInflight() {
    const dropped = [...this.posts.values()];
    this.posts.clear();
    for (const p of dropped) p.abort.abort();
    if (dropped.length) this.set({ sending: null });
    for (const p of dropped) this.show(p.line.section);
    for (const u of this.uploads.values()) u.abort.abort();
    this.uploads.clear();
  }

  /** Lets the device know when lines start to wait and when the last one went. */
  private tellLater() {
    if (this.delivering) return;
    const waiting = this.state.link !== "refused" && Boolean(this.store?.outbox.some((l) => l.state === "queued"));
    if (waiting === this.told) return;
    this.told = waiting;
    this.o.later(waiting);
  }

  /**
   * Sends what waits with no screen open, for the device to call while the app is closed. False when
   * something still waits that a later call could send.
   */
  async deliver(limitMs = DELIVER_MS): Promise<boolean> {
    const run = this.sendClosed(limitMs);
    this.delivery = run;
    const all = await run;
    // The device may ask again before the last time ended: both then end with the newer answer.
    return this.delivery === run ? all : this.delivery;
  }

  private async sendClosed(limitMs: number): Promise<boolean> {
    this.delivering += 1;
    let all = false;
    try {
      await this.start();
      await this.opened;
      return (all = await this.sendWaiting(limitMs));
    } finally {
      this.delivering -= 1;
      if (!this.delivering) {
        this.told = !all;
        this.tellLater();
      }
    }
  }

  private async sendWaiting(limitMs: number): Promise<boolean> {
    const end = Date.now() + limitMs;
    const stuck = this.flushing ? this.flushRun : null;
    const stuckAt = Date.now() + this.o.stuckMs;
    const waiting = () => this.store.outbox.some((l) => l.state === "queued");
    while (waiting() && Date.now() < end && !this.stopped) {
      if (!this.token || this.state.link === "refused") return true;
      if (!this.foreground && !this.flushing) {
        const hub = await this.pick();
        if (!hub) return false;
        if (!this.foreground && !this.flushing) {
          this.hub = hub;
          await Promise.race([this.flushOutbox(), sleep(end - Date.now())]);
          if (waiting()) return (this.state.link as LinkState) === "refused";
        }
      } else {
        await sleep(Math.min(TAKEN_MS, this.o.stuckMs));
        if (!this.foreground && this.flushing && this.flushRun === stuck && Date.now() > stuckAt) this.restartSends();
      }
    }
    await this.store.save();
    return !waiting();
  }

  /** A line that could not get through goes again soon, sooner after a short outage like a restart. */
  private flushLater() {
    if (this.stopped || this.flushTimer) return;
    const wait = Math.min(this.o.retryMs, 1000 * 2 ** this.flushTries);
    this.flushTries += 1;
    this.flushTimer = setTimeout(() => {
      this.flushTimer = null;
      void this.flushOutbox();
    }, wait);
  }

  // ---- the event stream -----------------------------------------------------------------

  private listen(hub: Hub) {
    if (!this.foreground || this.stopped) return;
    if (this.stream && this.stream.base === hub.base) return;
    // The round just read busy from this hub: opening the stream must not forget it.
    this.stopStream(false);
    const controller = new AbortController();
    const stream = { controller, base: hub.base, watchdog: null as ReturnType<typeof setTimeout> | null };
    this.stream = stream;
    this.readTurns(hub);
    // A connection that went quiet without closing, like a phone that changed networks, is
    // only noticed by the keepalives stopping.
    let heard = Date.now();
    const alive = () => {
      const now = Date.now();
      if (now - this.ticked > FROZEN_MS && this.stream === stream) {
        this.fallBehind();
        this.kick();
      }
      this.ticked = now;
      if (now - heard > HEARD_MS && this.stream === stream) {
        heard = now;
        this.set({ hubWatch: reached(this.state.hubWatch, now) });
      }
      if (stream.watchdog) clearTimeout(stream.watchdog);
      stream.watchdog = setTimeout(() => controller.abort(), this.o.pingS * 2500);
    };
    hub
      .events((event) => this.stream === stream && this.onEvent(hub, event), { ping: this.o.pingS, text: true, signal: controller.signal, alive })
      .catch(() => undefined)
      .finally(() => {
        if (stream.watchdog) clearTimeout(stream.watchdog);
        if (this.stream !== stream) return;
        this.stream = null;
        // The stream died on its own: the hub restarted or the line to it broke, and a send on
        // its way over the same line may never hear back.
        this.dropInflight();
        this.forgetLive();
        if (!this.stopped && this.foreground) setTimeout(() => this.kick(), this.o.streamRetryMs);
      });
  }

  /** Reads what is being written right now, again and ever less often until it is whole, as long as this stream is open. */
  private readTurns(hub: Hub) {
    const { stream } = this;
    if (!stream || this.readingTurns === stream) return;
    this.readingTurns = stream;
    void (async () => {
      for (let wait = TURNS_MS; ; wait = Math.min(wait * 2, this.o.retryMs)) {
        const asked = Date.now() / 1000;
        const live = await hub.turns().catch(() => null);
        if (this.stream !== stream) break;
        const whole = live !== null && this.written.load(live, asked);
        this.followWords();
        if (whole) break;
        await sleep(wait);
        if (this.stream !== stream) break;
      }
      if (this.readingTurns === stream) this.readingTurns = null;
    })();
  }

  private followWords() {
    const now = new Map<string, string>();
    for (const t of this.written.list()) {
      if (!this.newestAt.has(t.id)) this.newestAt.set(t.id, t.message ?? this.newest(t.section));
      if (this.written.text(t.id)) now.set(t.id, t.section);
      if (t.state === "done" && !this.handovers.has(t.id)) this.handovers.set(t.id, setTimeout(() => this.letGoOfWords(t.id), this.o.handoverMs));
    }
    for (const id of this.newestAt.keys()) if (!this.written.one(id)) this.forgetTurn(id);
    const was = this.wordy;
    this.wordy = now;
    const changed = new Set([...now].filter(([id]) => !was.has(id)).concat([...was].filter(([id]) => !now.has(id))).map(([, section]) => section));
    for (const section of changed) this.show(section);
  }

  private letGoOfWords(id: string) {
    const turn = this.written.one(id);
    if (turn) this.written.settle(turn);
    this.forgetTurn(id);
    this.followWords();
  }

  private forgetTurn(id: string) {
    clearTimeout(this.handovers.get(id));
    this.handovers.delete(id);
    this.newestAt.delete(id);
  }

  private handOver(section: string): LiveReply[] {
    return this.written.list().filter((t) => {
      if (t.section !== section || !this.written.text(t.id)) return false;
      const from = this.newestAt.get(t.id) ?? Infinity;
      const m = this.store.messages(section).findLast((x) => x.role === "assistant" && (x.id === t.reply || (x.id > from && t.clientId != null && String(x.meta?.client_id) === t.clientId)));
      if (m) this.replyKeys.set(m.id, `t${t.id}`);
      return m != null;
    });
  }

  private settleWords(turns: LiveReply[]) {
    for (const t of turns) {
      this.wordy.delete(t.id);
      this.forgetTurn(t.id);
      this.written.settle(t);
    }
  }

  private stopStream(forget = true) {
    const stream = this.stream;
    this.stream = null;
    if (forget) this.forgetLive();
    if (!stream) return;
    if (stream.watchdog) clearTimeout(stream.watchdog);
    stream.controller.abort();
  }

  /**
   * Turns and busy come only from the stream, so without it they are stale: a missed `done`
   * would keep him thinking for good. The next round reads busy again; his own line on its way
   * keeps its turn.
   */
  private forgetLive() {
    const turns: Record<string, Turn> = {};
    for (const l of this.store?.outbox ?? []) if (this.posts.has(l.clientId) && this.state.turns[l.section]) turns[l.section] = this.state.turns[l.section];
    if (this.state.busy.length || Object.keys(this.state.turns).length !== Object.keys(turns).length) this.set({ busy: [], turns });
    for (const id of [...this.live.keys()]) this.dropLive(id);
  }

  /** Words he is saying right now. They are only ever shown: no store, no outbox. */
  private hearLive(e: LiveWords) {
    if (typeof e.id !== "string" || typeof e.text !== "string") return;
    if (e.state === "gone" || !e.text) return this.dropLive(e.id);
    const was = this.live.get(e.id);
    if (was) clearTimeout(was.timer);
    const ttl = typeof e.ttl_s === "number" && e.ttl_s > 0 ? e.ttl_s : 6;
    this.live.set(e.id, { words: e, timer: setTimeout(() => this.dropLive(e.id), ttl * 1000) });
    this.showLive(e);
  }

  /** The practice has these answers in its own lines now, so they are no longer his live words. Null when no practice is on. */
  heardLive(ids: (string | null)[] | null) {
    for (const [id, { words }] of [...this.live]) if (words.section === PRACTICE && (!ids || ids.includes(id))) this.dropLive(id);
  }

  private dropLive(id: string) {
    const was = this.live.get(id);
    if (!was) return;
    clearTimeout(was.timer);
    this.live.delete(id);
    this.showLive(was.words);
  }

  private showLive(e: LiveWords) {
    if (e.section === PRACTICE) {
      const now = [...this.live.values()].map((l) => l.words).filter((w) => w.section === PRACTICE);
      this.set({ practiceLive: now[now.length - 1] ?? null });
    } else if (this.store) this.show(e.section);
  }

  private onEvent(hub: Hub, event: HubEvent) {
    const section = typeof (event as { section?: unknown }).section === "string" ? ((event as { section: string }).section) : null;
    if (event.kind === "turn" || event.kind === "turn_text") {
      if (!this.written.apply(event, Date.now() / 1000)) this.readTurns(hub);
      this.followWords();
    }
    switch (event.kind) {
      case "message":
        if (section) void this.wants(hub, section, (event as { id?: unknown }).id).catch(() => undefined);
        break;
      case "voiced": {
        // The desk says which voice spoke a reply after the reply itself is stored.
        const e = event as { id?: unknown; voice?: Voice | null };
        const held = section ? this.store.messages(section).find((m) => m.id === e.id) : undefined;
        if (!section || !held) break;
        this.store.addMessages(section, [{ ...held, voice: e.voice ?? null }]);
        this.show(section);
        this.saveSoon();
        break;
      }
      case "restarting": {
        const reason = (event as { reason?: unknown }).reason;
        this.watch((w) => restarting(w, typeof reason === "string" ? reason : "", Date.now()));
        break;
      }
      case "read": {
        const id = (event as { id?: unknown }).id;
        if (section && typeof id === "number") this.readElsewhere(section, id);
        break;
      }
      case "sections":
        void this.syncSections(hub)
          .then(() => this.showAll())
          .catch(() => undefined);
        break;
      case "turn": {
        if (!section) break;
        const e = event as { state?: string; step?: unknown; tool?: unknown };
        if (e.state === "thinking" || e.state === "doing") {
          const was = this.state.turns[section];
          this.setTurn(section, {
            state: e.state,
            step: typeof e.step === "string" ? e.step : (was?.step ?? ""),
            tool: typeof e.tool === "string" ? e.tool : (was?.tool ?? ""),
          });
        } else {
          const other = this.written.list().find((t) => t.section === section && t.state !== "done");
          const last = other?.steps.at(-1);
          this.setTurn(section, other ? { state: last ? "doing" : "thinking", step: last?.step ?? "", tool: last?.tool ?? "" } : null);
          void this.wants(hub, section, (event as { id?: unknown }).id)
            .then(() => this.askHanded(hub))
            .catch(() => undefined);
        }
        break;
      }
      case "question": {
        const q = (event as { question?: Question }).question;
        if (!q || typeof q.id !== "string") break;
        const asked = { ...q, section: q.section ?? section, message: q.message ?? ((event as { message?: number }).message ?? null) };
        this.store.patchQuestion(asked);
        this.noteDen((read) => (read.questions.add(asked.id), read.dealt.delete(asked.id)));
        const rest = this.store.questions.filter((x) => x.id !== q.id);
        this.store.setQuestions(answerable(asked) ? [asked, ...rest] : rest);
        this.set({ questions: this.store.questions.filter(answerable) });
        if (asked.state === "answered" || asked.state === "cancelled" || asked.state === "expired") this.unneed(asked.id);
        if (asked.section) this.show(asked.section);
        this.saveSoon();
        break;
      }
      case "needs": {
        const needs = (event as { needs?: unknown }).needs;
        if (!Array.isArray(needs)) break;
        this.noteDen((read) => (read.needs = true));
        this.takeNeeds((needs as Need[]).filter((n) => !this.dealing.has(n.id)));
        break;
      }
      case "task": {
        const task = (event as { task?: Task }).task;
        if (!task || typeof task.id !== "string") break;
        this.store.patchTask(task);
        this.noteDen((read) => read.tasks.add(task.id));
        this.set({ tasks: this.store.tasks });
        this.saveSoon();
        break;
      }
      case "panel": {
        const changed = (event as { modules?: unknown }).modules;
        if (!Array.isArray(changed)) break;
        const tick = { ...this.state.panelTick };
        for (const id of changed) if (typeof id === "string") tick[id] = (tick[id] ?? 0) + 1;
        this.set({ panelTick: tick });
        break;
      }
      case "busy": {
        const turns = (event as { turns?: unknown }).turns;
        if (!Array.isArray(turns)) break;
        this.noteDen((read) => (read.busy = true));
        this.set({ busy: turns as BusyTurn[] });
        break;
      }
      case "live_words":
        this.hearLive(event as LiveWords);
        break;
      case "dialogue":
      case "calls":
        void this.talks.load(hub);
        break;
      case "coach":
        this.set({ practiceTick: this.state.practiceTick + 1 });
        break;
      case "claude_auth": {
        const needed = (event as { needed?: unknown }).needed;
        if (typeof needed === "boolean") this.set({ claude: { ...(this.state.claude ?? { since: null, token: false, signing_in: false, url: "" }), needed } });
        void this.syncClaude(hub);
        break;
      }
      case "phone":
        if ((event as { cmd?: unknown }).cmd === "report") this.onPhoneRequest?.();
        break;
      case "memory":
      case "learned":
        if (event.kind === "memory" || (event as { what?: unknown }).what === "fact") this.set({ memoryTick: this.state.memoryTick + 1 });
        break;
    }
  }

  // ---- state ----------------------------------------------------------------------------

  private setTurn(section: string, turn: Omit<Turn, "since"> | null) {
    const turns = { ...this.state.turns };
    if (turn) turns[section] = { ...turn, since: this.state.turns[section]?.since ?? Date.now() / 1000 };
    else delete turns[section];
    this.set({ turns });
  }

  private speak() {
    if (!this.foreground) return;
    if (this.speakTimer) clearTimeout(this.speakTimer);
    this.set({ speaking: true });
    this.speakTimer = setTimeout(() => this.set({ speaking: false }), this.o.speakMs);
  }

  private showAll() {
    const ids = new Set([...this.store.sections.map((s) => s.id), ...this.store.outbox.map((l) => l.section), MAIN]);
    const conversations: Record<string, Shown[]> = {};
    for (const id of ids) {
      this.takeIn(id);
      conversations[id] = this.lines(id);
    }
    const over = [...ids].flatMap((id) => this.handOver(id));
    if (over.length) for (const id of new Set(over.map((t) => t.section))) conversations[id] = this.lines(id, over);
    this.set({ conversations, unread: this.unread() });
    this.settleWords(over);
    for (const id of ids) this.see(id);
  }

  private show(section: string) {
    this.takeIn(section);
    const over = this.handOver(section);
    this.set({ conversations: { ...this.state.conversations, [section]: this.lines(section, over) }, unread: this.unread() });
    this.settleWords(over);
    this.see(section);
  }

  /** A section's messages, minus the ones a later edit replaced, then his lines still waiting. */
  private lines(section: string, over: LiveReply[] = []): Shown[] {
    const out: Shown[] = [];
    for (const m of this.store.messages(section)) {
      const meta = m.meta ?? null;
      if (meta?.superseded_by != null) continue;
      const clientId = meta?.client_id != null ? String(meta.client_id) : null;
      const his = clientId != null && m.role === "user";
      const persona = typeof m.persona === "string" && m.persona ? m.persona : typeof meta?.persona === "string" ? meta.persona : null;
      const spoken = clientId != null ? this.live.get(clientId) : undefined;
      if (spoken) {
        clearTimeout(spoken.timer);
        this.live.delete(clientId!);
        this.wasLive.add(clientId!);
      }
      const key = his && this.wasLive.has(clientId) ? `w${clientId}` : his && this.mine.has(clientId) ? `o${clientId}` : (this.replyKeys.get(m.id) ?? `m${m.id}`);
      let row = this.rows.get(m);
      if (row?.key !== key) this.rows.set(m, (row = { key, id: m.id, role: m.role, text: m.text, ts: m.ts, meta, persona, state: "sent", clientId, error: null, expressive: m.expressive ?? null, voice: m.voice ?? null }));
      out.push(row!);
    }
    for (const l of this.store.outbox) {
      if (l.section !== section) continue;
      this.mine.add(l.clientId);
      const state = l.state === "failed" ? "failed" : this.posts.has(l.clientId) ? "sending" : "queued";
      out.push({ key: `o${l.clientId}`, id: null, role: "user", text: l.text, ts: l.created, meta: l.files || l.reply ? { ...(l.files ? { attachments: l.files } : {}), ...(l.reply ? { reply_to: l.reply } : {}) } : null, persona: null, state, clientId: l.clientId, error: l.error, held: this.holds(this.hub, l) });
    }
    for (const { words: w } of this.live.values()) {
      if (w.section !== section) continue;
      out.push({ key: `w${w.id}`, id: null, role: "user", text: w.text, ts: w.since, meta: null, persona: w.persona || null, state: "live", clientId: w.id, error: null });
    }
    for (const t of this.written.list()) {
      if (t.section !== section || !this.written.text(t.id) || over.includes(t)) continue;
      out.push({ key: `t${t.id}`, id: null, role: "assistant", text: "", ts: t.since, meta: null, persona: t.persona ?? null, state: "live", clientId: null, error: null, turn: t.id });
    }
    return out;
  }

  private saveSoon() {
    if (this.saveTimer || this.stopped) return;
    this.saveTimer = setTimeout(() => {
      this.saveTimer = null;
      void this.store.save().catch(() => undefined);
      void this.rooms.save().catch(() => undefined);
    }, 400);
  }
}
