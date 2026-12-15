import type { Voice } from "../cues";
import type { Persona } from "../persona";
import type { Disk, Secrets } from "./disk";
import { Hub, HubError, type Fetch, type HookNaming, type HookRecipe, type HookRecipeBody } from "./hub";
import { emptyWatch, LOAD_EVERY_MS, loaded, missed, reached, readWatch, restarting, type HubWatch } from "./hubload";
import { flush } from "./outbox";
import { readPairing } from "./pair";
import { newClientId, Store, type Device, type Outgoing } from "./store";
import { arrived, elsewhere, hidden, left, reach, said, seenTo, startAt, type Arrival, type Mark } from "./unread";
import type { AppRelease, ApprovalRule, Attached, CameraStatus, ChatReply, ClaudeAuth, Block, BusyTurn, Fact, FactDetail, HubEvent, LiveWords, MemoryExport, MemoryFact, MemoryPage, Message, Need, Question, Reason, Reminder, ReplyLink, Resolved, Section, Task, Trip } from "./wire";

/** Where the hub watch is kept on disk. */
const WATCH_KEY = "hubwatch";

/** How far back a reply's voice is asked for again. */
const UNVOICED_S = 24 * 3600;
const UNVOICED_LINES = 30;

/** A reply to a line older than this only shows: nothing speaks up long after he asked. */
const ALOUD_S = 30 * 60;

/** The main conversation, the one the den talks in. */
export const MAIN = "diablo";
const SHARE_MS = 1000;
const LEAVE_MS = 1000;
const FROZEN_MS = 150_000;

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
  /** The hubs the build knows, in order of preference: the Pi, then the standby. */
  hubs: string[];
  /** How this device is named on the hub. */
  deviceName: string;
  /** How the hub names where a line came from: `phone`, `web`. */
  source: string;
  /** Rounds while online; the event stream does the real work in between. */
  pollMs?: number;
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
  leaveMs?: number;
  shareMs?: number;
};

function failed(error: unknown): Failed {
  return error instanceof HubError ? { error: error.message, status: error.status } : { error: String(error), status: 0 };
}

/** What a pairing link is remembered by once the hub answered it. */
const linkKey = (code: string, host: string | null) => `${host ?? ""} ${code}`;

const unique = (list: string[]) => [...new Set(list.map((h) => h.replace(/\/+$/, "")))];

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
  /** The send on its way, aborted when the hub it went to is gone so the line goes again. */
  private inflight: AbortController | null = null;
  /** Bumped by reconnect: a send run from before it can no longer touch the outbox. */
  private flushRun = 0;
  private flushTries = 0;
  /** The device was told a reply is on its way that will be read aloud. */
  private awaited = false;
  /** When he sent a failed line again, in seconds, by its client id. */
  private readonly resent = new Map<string, number>();
  /** Answers to questions on their way to the hub. */
  private answering = 0;
  private nudging = 0;
  private readonly o: Required<EngineOptions>;
  private markOpen!: () => void;
  /** Resolves once the store is read. Everything he does waits for it, so nothing is dropped. */
  private readonly opened = new Promise<void>((resolve) => (this.markOpen = resolve));

  private looks = new Map<string, Look>();
  private leaving = new Map<string, ReturnType<typeof setTimeout>>();
  private behind = true;
  private away = 0;
  private ticked = Date.now();
  private attended = true;
  private reads: Record<string, number> | null = null;
  private shareTimer: ReturnType<typeof setTimeout> | null = null;

  state: EngineState = {
    ready: false,
    link: "starting",
    hub: null,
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
    this.o = { pollMs: 60_000, retryMs: 15_000, streamRetryMs: 3000, pingS: 30, speakMs: 2500, leaveMs: LEAVE_MS, shareMs: SHARE_MS, aloud: SILENT, ...options };
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  };

  getState = () => this.state;

  private set(patch: Partial<EngineState>) {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((fn) => fn());
  }

  async start(): Promise<void> {
    if (this.started) return;
    this.started = true;
    const [store, token, watch] = await Promise.all([
      Store.open(this.o.disk),
      this.o.secrets.get().catch(() => null),
      this.o.disk.read(WATCH_KEY).catch(() => null),
    ]);
    this.store = store;
    this.token = token;
    for (const [section, mark] of Object.entries(store.marks)) this.mark(section, hidden(mark));
    for (const { id } of store.sections) if (!store.marks[id] && store.messages(id).length) this.mark(id, startAt(this.newest(id)));
    this.markOpen();
    this.set({
      ready: true,
      answered: store.answered.map((a) => a.key),
      device: token ? store.device : null,
      sections: store.sections,
      questions: store.questions.filter(answerable),
      tasks: store.tasks,
      needs: store.needs,
      hubWatch: readWatch(watch),
    });
    this.showAll();
    this.kick();
  }

  /** Stops every timer and the stream, and writes what is left. For tests and teardown. */
  async stop(): Promise<void> {
    this.stopped = true;
    this.stopStream();
    for (const t of [this.timer, this.saveTimer, this.speakTimer, this.flushTimer, this.shareTimer, ...this.leaving.values()]) if (t) clearTimeout(t);
    if (this.store) await this.store.save();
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
  }

  /** Runs a round now, or right after the one running. */
  kick() {
    if (!this.started || this.stopped || !this.foreground || !this.store) return;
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
    return Object.fromEntries(Object.entries(this.store.marks).map(([section, m]) => [section, m.line]));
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
  async send(text: string, section = MAIN, answers?: string, files: Attached[] = [], where: string[] = [], reply?: ReplyLink, agent?: Persona | null): Promise<void> {
    const line = text.trim();
    if (!line && !files.length) return;
    await this.opened;
    const clientId = newClientId(this.o.source);
    if (answers) {
      this.store.addAnswered(answers, clientId);
      this.set({ answered: this.store.answered.map((a) => a.key) });
    }
    await this.store.enqueue(section, line, clientId, files, undefined, where, reply, agent);
    this.change(section, said);
    this.show(section);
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
    this.awaitAloud();
    void this.flushOutbox();
  }

  /**
   * Starts the link over: the send on its way and the stream are dropped, lines that failed go
   * back in the queue, and the hubs are asked again at once. What is queued goes once one answers.
   */
  async reconnect(): Promise<void> {
    await this.opened;
    this.flushRun += 1;
    this.flushing = false;
    this.inflight?.abort();
    this.inflight = null;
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

  async discard(clientId: string): Promise<void> {
    await this.opened;
    const line = this.store.outbox.find((l) => l.clientId === clientId);
    if (!line) return;
    await this.store.drop(clientId);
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
    const restore = () => {
      if (had && !this.state.questions.some((q) => q.id === question.id)) this.set({ questions: [question, ...this.state.questions] });
      need();
    };
    if (quietly(question, answer)) return this.tapped(hub, () => hub.answer(question.id, answer, newClientId(this.o.source), this.o.source), restore);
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
      this.setTurn(section, null);
      this.answering -= 1;
      this.settleAloud();
    }
  }

  async dismissTask(id: string): Promise<string | null> {
    const hub = this.hub;
    if (!hub) return "The hub has to be there to take an answer.";
    return this.tapped(hub, () => hub.dismissTask(id), this.unneed(id));
  }

  private async tapped(hub: Hub, send: () => Promise<unknown>, restore: () => void): Promise<string | null> {
    try {
      await send();
      void this.syncDen(hub).catch(() => undefined);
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
    if (!this.awaited || this.answering || (this.state.link !== "refused" && this.store.outbox.some((l) => l.state === "queued"))) return;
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

  /** What he will remind you of, soonest first as the hub lists it. Null when no hub answers. */
  async reminders(): Promise<Reminder[] | null> {
    return (await this.hub?.reminders().catch(() => null)) ?? null;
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
      return await hub.nextTrip();
    } catch (error) {
      return error instanceof HubError && error.status === 404 ? null : undefined;
    }
  }

  async usage(days: number): Promise<unknown> {
    return (await this.hub?.usage(days).catch(() => null)) ?? null;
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
    return (await this.hub?.panel(section).catch(() => null)) ?? null;
  }

  /** Questions that no longer wait, newest first: answered, expired, withdrawn or replaced. Null offline. */
  async settled(): Promise<Question[] | null> {
    const hub = this.hub;
    if (!hub) return null;
    try {
      return (await hub.questions(["answered", "expired", "cancelled", "superseded"])).filter((q) => !String(q.conv ?? "").startsWith("web-"));
    } catch {
      return null;
    }
  }

  /** His standing approvals, newest first, or null while no hub answers. */
  async rules(): Promise<ApprovalRule[] | null> {
    return (await this.hub?.rules().catch(() => null)) ?? null;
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
  memoryShown: MemoryPage | null = null;

  /** His memory by stage, searched on the hub. Null while no hub answers. */
  async memory(q = ""): Promise<MemoryPage | null> {
    const page = (await this.hub?.memory(q).catch(() => null)) ?? null;
    if (page && !q) this.memoryShown = page;
    return page;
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
    this.set({ tasks: this.store.tasks });
    void this.hub?.taskSeen(taskId).catch(() => undefined);
    this.saveSoon();
  }

  /** Fetches the page of messages before the oldest one held. False when there are none. */
  async older(section = MAIN): Promise<boolean> {
    await this.opened;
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
    if (!this.hub || !this.token) return null;
    return this.hub.practice().catch(() => null);
  }

  /** His words by colour as the hub has them, or null while no hub answers. */
  async practiceWords(): Promise<unknown> {
    if (!this.hub || !this.token) return null;
    return this.hub.practiceWords().catch(() => null);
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
  async answerPractice(text: string, item: string): Promise<{ other: boolean; reply: string; persona: string | null } | null> {
    if (!this.hub || !this.token) return null;
    return this.hub.answerPractice(text, item, newClientId(this.o.source), this.o.source).catch(() => null);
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
    if (link.host && !this.hubs().includes(link.host)) {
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
    this.set({ pairing: { working: true, error: null, confirm: null } });
    let why = "No hub answered. Is Tailscale on?";
    for (const base of host ? [host] : this.hubs()) {
      let paired;
      try {
        paired = await new Hub(base, null, this.o.fetch).pair(code, this.o.deviceName);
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
      if (before && before.hub !== base) this.store.forgetHub();
      // Only the hub that paired is kept beside the build's own: a token never goes to a hub
      // that an older pairing named.
      this.store.setExtraHubs(this.o.hubs.includes(base) ? [] : [base]);
      await this.o.secrets.set(paired.token);
      this.token = paired.token;
      const device: Device = { id: paired.device.id, name: paired.device.name, hub: base };
      this.store.setDevice(device);
      this.store.addTriedLink(linkKey(code, host));
      await this.store.save();
      // The old pairing goes, so the hub keeps one device per phone.
      if (before && oldToken && before.id !== device.id) void new Hub(before.hub, oldToken, this.o.fetch).revokeDevice(before.id).catch(() => undefined);
      this.stopStream();
      this.set({ device, link: "starting", sections: this.store.sections, pairing: { working: false, error: null, confirm: null } });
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
    this.hub = null;
    this.store.setDevice(null);
    await this.store.save();
    this.stopStream();
    this.set({ device: null, link: "unpaired" });
    if (this.awaited) {
      this.awaited = false;
      this.o.aloud.waiting(false);
    }
    return heard;
  }

  // ---- rounds ---------------------------------------------------------------------------

  private hubs(): string[] {
    return unique([...(this.store?.extraHubs ?? []), ...this.o.hubs]);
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
    this.timer = setTimeout(() => this.kick(), this.state.link === "online" ? this.o.pollMs : this.o.retryMs);
  }

  /** The first hub that answers, in order. */
  private async pick(): Promise<Hub | null> {
    for (const base of this.hubs()) {
      const hub = new Hub(base, this.token, this.o.fetch);
      try {
        await hub.ping();
        return hub;
      } catch {
        // the next one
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
    const away = this.away;
    const hub = await this.pick();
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
      await this.syncSections(hub);
      await this.syncReads(hub);
      void this.flushOutbox();
      for (const s of this.state.sections.filter(visible)) {
        try {
          await this.pull(hub, s.id);
        } catch (error) {
          // One section the hub cannot give, a deleted one say, is that section's problem. Only
          // a refusal or a silent hub is the link's.
          const status = error instanceof HubError ? error.status : 0;
          if (status === 0 || status === 401 || status === 403) throw error;
        }
      }
      if (away === this.away) this.behind = false;
      this.shareSoon();
      await this.syncDen(hub);
      void this.syncClaude(hub);
      if (this.token) void this.syncLoad(hub, back);
      this.set({ link: "online", hub: hub.base, pairing: this.state.pairing.error ? { ...this.state.pairing, error: null } : this.state.pairing });
      this.listen(hub);
    } catch (error) {
      const status = error instanceof HubError ? error.status : 0;
      this.stopStream();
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
    this.set({ sections: this.store.sections });
  }

  private async syncDen(hub: Hub) {
    const [questions, tasks, busy, needs] = await Promise.all([hub.questions(), hub.tasks(), hub.busy(), hub.needs()]);
    this.store.setQuestions(questions);
    this.store.setTasks(tasks);
    this.store.setNeeds(needs);
    this.set({ questions: questions.filter(answerable), tasks, busy, needs });
  }

  private takeNeeds(needs: Need[] | null) {
    this.store.setNeeds(needs);
    this.set({ needs });
    this.saveSoon();
  }

  private unneed(id: string): () => void {
    const gone = this.state.needs?.find((n) => n.id === id);
    if (gone) this.takeNeeds(this.state.needs!.filter((n) => n.id !== id));
    return () => {
      if (gone && this.state.needs && !this.state.needs.some((n) => n.id === id)) this.takeNeeds([...this.state.needs, gone]);
    };
  }

  /** A hub from before Claude's sign-in has no such route: there is nothing to show. */
  private async syncClaude(hub: Hub) {
    try {
      const claude = await hub.claudeAuth();
      if (this.hub === hub) this.set({ claude });
    } catch (error) {
      if (error instanceof HubError && error.status === 404 && this.hub === hub) this.set({ claude: null });
    }
  }

  /** Fetches a section past its cursor; the first pull takes the newest page. */
  private async pull(hub: Hub, section: string) {
    const held = this.store.cursor(section);
    const first = held == null;
    const unvoiced = this.unvoiced(section);
    let cursor = held != null && unvoiced != null ? Math.min(held, unvoiced - 1) : held;
    let fresh = false;
    for (let page = 0; page < 10; page++) {
      const batch = await hub.messages(section, cursor == null ? { limit: 200 } : { after: cursor, limit: 200 });
      if (!batch.length) break;
      const before = new Set(this.store.messages(section).map((m) => m.id));
      this.store.addMessages(section, batch);
      if (batch.some((m) => m.role === "assistant" && !before.has(m.id))) fresh = true;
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
      const out = await flush(this.store, (line) => (mine() ? this.sendLine(hub, line) : Promise.reject(new HubError(0, "reconnecting"))), {
        hold: (line) => !mine() || (hub.standby && Boolean(line.files?.length)),
        started: (line) => {
          this.set({ sending: line.clientId });
          if (!this.state.turns[line.section]) this.setTurn(line.section, { state: "thinking", step: "", tool: "" });
          this.show(line.section);
        },
        finished: (line, outcome, reply) => {
          if (!mine()) return;
          this.set({ sending: null });
          // A line that only has to wait may still be running on the hub: its turn stays until the stream says it ended.
          if (outcome !== "wait") this.setTurn(line.section, null);
          this.show(line.section);
          if (outcome === "sent" && reply) this.readAloud(reply, this.resent.get(line.clientId) ?? line.created);
          if (outcome !== "wait") this.resent.delete(line.clientId);
        },
      });
      if (!mine()) return;
      if (out.sent) this.speak();
      if (out.stopped === "wait") this.flushLater();
      else this.flushTries = 0;
      if (out.stopped === "unpaired") {
        this.stopStream();
        this.set({ link: "refused" });
      }
    } finally {
      if (mine()) {
        this.flushing = false;
        this.settleAloud();
      }
      this.saveSoon();
    }
  }

  /**
   * One line to the hub. The send is dropped as soon as that hub is known to be gone (its stream
   * died, no hub answered, or a reconnect), even when the connection itself never says so; the
   * client id makes sending it again safe.
   */
  private sendLine(hub: Hub, line: Outgoing): Promise<ChatReply> {
    const abort = new AbortController();
    this.inflight = abort;
    const gone = new Promise<never>((_, reject) => abort.signal.addEventListener("abort", () => reject(new HubError(0, "the hub went away")), { once: true }));
    const sent = hub.chat(line.section, line.text, line.clientId, this.o.source, line.files?.map((f) => f.id), line.where, abort.signal, line.reply?.id, this.readsAloud(), line.agent);
    return Promise.race([sent, gone]).finally(() => {
      if (this.inflight === abort) this.inflight = null;
    });
  }

  private dropInflight() {
    this.inflight?.abort();
    this.inflight = null;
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
    // A connection that went quiet without closing, like a phone that changed networks, is
    // only noticed by the keepalives stopping.
    const alive = () => {
      if (stream.watchdog) clearTimeout(stream.watchdog);
      stream.watchdog = setTimeout(() => controller.abort(), this.o.pingS * 2500);
    };
    hub
      .events((event) => this.onEvent(hub, event), { ping: this.o.pingS, signal: controller.signal, alive })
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
    for (const l of this.store?.outbox ?? []) if (l.clientId === this.state.sending && this.state.turns[l.section]) turns[l.section] = this.state.turns[l.section];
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
    switch (event.kind) {
      case "message":
        if (section) void this.pull(hub, section).catch(() => undefined);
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
          this.setTurn(section, null);
          void this.pull(hub, section).catch(() => undefined);
        }
        break;
      }
      case "question": {
        const q = (event as { question?: Question }).question;
        if (!q || typeof q.id !== "string") break;
        const asked = { ...q, section: q.section ?? section, message: q.message ?? ((event as { message?: number }).message ?? null) };
        this.store.patchQuestion(asked);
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
        if (Array.isArray(needs)) this.takeNeeds(needs as Need[]);
        break;
      }
      case "task": {
        const task = (event as { task?: Task }).task;
        if (!task || typeof task.id !== "string") break;
        this.store.patchTask(task);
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
        if (Array.isArray(turns)) this.set({ busy: turns as BusyTurn[] });
        break;
      }
      case "live_words":
        this.hearLive(event as LiveWords);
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
    this.set({ conversations, unread: this.unread() });
    for (const id of ids) this.see(id);
  }

  private show(section: string) {
    this.takeIn(section);
    this.set({ conversations: { ...this.state.conversations, [section]: this.lines(section) }, unread: this.unread() });
    this.see(section);
  }

  /** A section's messages, minus the ones a later edit replaced, then his lines still waiting. */
  private lines(section: string): Shown[] {
    const out: Shown[] = [];
    for (const m of this.store.messages(section)) {
      const meta = m.meta ?? null;
      if (meta?.superseded_by != null) continue;
      const clientId = meta?.client_id != null ? String(meta.client_id) : null;
      const persona = typeof m.persona === "string" && m.persona ? m.persona : typeof meta?.persona === "string" ? meta.persona : null;
      const spoken = clientId != null ? this.live.get(clientId) : undefined;
      if (spoken) {
        clearTimeout(spoken.timer);
        this.live.delete(clientId!);
        this.wasLive.add(clientId!);
      }
      out.push({ key: clientId != null && m.role === "user" && this.wasLive.has(clientId) ? `w${clientId}` : `m${m.id}`, id: m.id, role: m.role, text: m.text, ts: m.ts, meta, persona, state: "sent", clientId, error: null, expressive: m.expressive ?? null, voice: m.voice ?? null });
    }
    for (const l of this.store.outbox) {
      if (l.section !== section) continue;
      const state = l.state === "failed" ? "failed" : this.state.sending === l.clientId ? "sending" : "queued";
      out.push({ key: `o${l.clientId}`, id: null, role: "user", text: l.text, ts: l.created, meta: l.files || l.reply ? { ...(l.files ? { attachments: l.files } : {}), ...(l.reply ? { reply_to: l.reply } : {}) } : null, persona: null, state, clientId: l.clientId, error: l.error });
    }
    for (const { words: w } of this.live.values()) {
      if (w.section !== section) continue;
      out.push({ key: `w${w.id}`, id: null, role: "user", text: w.text, ts: w.since, meta: null, persona: w.persona || null, state: "live", clientId: w.id, error: null });
    }
    return out;
  }

  private saveSoon() {
    if (this.saveTimer || this.stopped) return;
    this.saveTimer = setTimeout(() => {
      this.saveTimer = null;
      void this.store.save().catch(() => undefined);
    }, 400);
  }
}
