import type { Acted, ChatLine, WebTouch, WebView, AppRelease, ApprovalRule, CameraStatus, ClaudeAuth, Attached, Block, BusyTurn, ChatReply, Fact, FactDetail, Health, HubEvent, LiveTurn, LoadSnapshot, MemoryExport, MemoryFact, MemoryPage, Message, Need, Paired, Question, Reason, Reminder, Resolved, Section, StandbyStatus, Talk, TalkEntry, Task, Trip, WhoAmI } from "./wire";
import type { Persona } from "../persona";
import type { Spoken } from "../practiceVoice.types";

export const TOKEN_HEADER = "X-Diablo-Token";

/** A failed call. `status` 0 means the hub never answered. */
export class HubError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "HubError";
  }
}

/** One app's hooks, for the hub to name: each hook's id, kind, raw name and a few lines. */
export type HookRecipe = { name: string; app: string; hook: string; description: string };
export type HookRecipeBody = { app: string; hook: string; title: string; intent: Record<string, unknown>; params: string[] };
export type HookNaming = { package: string; label: string; hooks: { id: string; kind: string; name: string; lines: string[] }[] };

/** The platform's fetch. The phone passes expo/fetch, whose body can be read as it arrives. */
export type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

const LONG = 10 * 60_000;
/** The hub waits up to 12 s on the model, then answers from its name search. */
const RESOLVE_MS = 15_000;
const UPLOAD = 3 * 60_000;
/** The hub gives Claude up to 90 s to look at a food photo. */
const MEAL_PHOTO = 120_000;
/** The hub gives the product database eight seconds. */
const PRODUCT = 20_000;
/** A practice answer no list settles goes past a model first. */
const PRACTICE = 20_000;
/** A big app is named in a few calls of up to two minutes each; past this the saved names are read instead. */
const NAMING = 5 * 60_000;
const USAGE = 30_000;
/** A cold hub asks GitHub first, which can take a while. */
const RELEASE = 30_000;
/** The hub waits up to 25 s for claude to show its sign-in link. */
const CLAUDE_LOGIN = 45_000;
/** The hub waits up to 60 s for the token, then checks it with a real claude run of up to 90 s. */
const CLAUDE_CODE = 200_000;

/** The line in an answer that this app is to send, or null: a hub that sent it itself says so. */
export function readChatLine(v: unknown): ChatLine | null {
  const o = (v ?? {}) as Record<string, unknown>;
  if (typeof o.text !== "string" || !o.text.trim() || o.sent === true) return null;
  return {
    text: o.text,
    section: typeof o.section === "string" && o.section ? o.section : "diablo",
    agent: o.agent === "milim" || o.agent === "diablo" ? o.agent : null,
    where: Array.isArray(o.where) ? o.where.filter((x): x is string => typeof x === "string") : [],
  };
}

/**
 * The hub's HTTP API at one base URL: the Pi, the standby, or `""` for the same origin in the
 * browser. Every call but health and pairing carries the token.
 */
export class Hub {
  constructor(
    readonly base: string,
    readonly token: string | null,
    private readonly fetchFn: Fetch,
    private readonly timeoutMs = 10_000,
    private readonly current: () => boolean = () => true,
  ) {}

  /** The standby serves while the Pi is away, and has none of its files. Known after a ping. */
  standby = false;

  /**
   * Milliseconds the hub took to answer health, or throws. The Pi answers in milliseconds, but
   * with its SD card stalled it took over 2 s, so a busy hub is not mistaken for a gone one.
   */
  async ping(timeoutMs = 6000): Promise<number> {
    const started = Date.now();
    const health = await this.call<Health>("GET", "/v1/health", undefined, { auth: false, timeoutMs });
    this.standby = health.role === "standby";
    return Date.now() - started;
  }

  pair(code: string, name: string): Promise<Paired> {
    return this.call("POST", "/v1/pair", { code, name }, { auth: false });
  }

  /** A browser that came in through Diablo's tailnet name pairs with no code. */
  pairTailnet(name: string): Promise<Paired> {
    return this.call("POST", "/v1/pair/tailnet", { name }, { auth: false });
  }

  whoami(): Promise<WhoAmI> {
    return this.call("GET", "/v1/whoami");
  }

  standbyStatus(): Promise<StandbyStatus> {
    return this.call("GET", "/v1/standby/status", undefined, { auth: false, timeoutMs: 6000 });
  }

  async revokeDevice(id: number): Promise<void> {
    await this.call("DELETE", `/v1/devices/${id}`);
  }

  async sections(): Promise<Section[]> {
    return (await this.call<{ sections?: Section[] }>("GET", "/v1/sections")).sections ?? [];
  }

  /** Oldest first. With no `after` it is the newest page; `before` pages backwards. */
  async messages(section: string, page: { after?: number; before?: number; limit?: number } = {}): Promise<Message[]> {
    const q = new URLSearchParams({ limit: String(page.limit ?? 200) });
    if (page.after) q.set("after", String(page.after));
    if (page.before) q.set("before", String(page.before));
    return (await this.call<{ messages?: Message[] }>("GET", `/v1/sections/${enc(section)}/messages?${q}`)).messages ?? [];
  }

  async readMarks(): Promise<Record<string, number>> {
    return (await this.call<{ read?: Record<string, number> }>("GET", "/v1/read")).read ?? {};
  }

  async markRead(section: string, id: number): Promise<number> {
    return (await this.call<{ id: number }>("POST", "/v1/read", { section, id })).id;
  }

  /** One turn. The hub never runs the same client id twice, so a retry is safe. `aloud` says the reply will be read out here, `agent` who he picked to answer. */
  async chat(section: string, text: string, clientId: string, source: string, attachments: string[] = [], where: string[] = [], signal?: AbortSignal, replyTo?: number, aloud = false, agent?: Persona): Promise<ChatReply> {
    const body = { text, section, source, client_id: clientId, ...(attachments.length ? { attachments } : {}), ...(where.length ? { where } : {}), ...(replyTo != null ? { reply_to: replyTo } : {}), ...(aloud ? { aloud: true } : {}), ...(agent ? { agent } : {}) };
    const out = await this.call<Partial<ChatReply>>("POST", "/v1/chat", body, { timeoutMs: LONG, signal });
    return { reply: out.reply ?? "", id: out.id ?? 0, user_id: out.user_id ?? 0, section: out.section ?? section, objects: out.objects ?? [], answered: out.answered, persona: out.persona };
  }

  /** What his plain words most likely meant: "the bouncy thing on my toes" to Pogo hops. */
  async resolve(kind: string, text: string, signal?: AbortSignal): Promise<Resolved> {
    return await this.call<Resolved>("POST", "/v1/resolve", { kind, text }, { timeoutMs: RESOLVE_MS, signal });
  }

  /** The plain names of hooks the hub has saved, every app's or one app's. */
  async hookNames(pkg?: string): Promise<Record<string, Record<string, string>>> {
    const q = pkg ? `?app=${enc(pkg)}` : "";
    return (await this.call<{ apps?: Record<string, Record<string, string>> }>("GET", `/v1/phone/hooks/names${q}`)).apps ?? {};
  }

  /** Names an app's hooks that have no name yet, one model call per app, and answers all its names. */
  async nameHooks(body: HookNaming): Promise<Record<string, string>> {
    return (await this.call<{ names?: Record<string, string> }>("POST", "/v1/phone/hooks/names", body, { timeoutMs: NAMING })).names ?? {};
  }

  /** The recipes that came from a hook row, every app's or one app's. */
  async hookRecipes(pkg?: string): Promise<HookRecipe[]> {
    const q = pkg ? `?app=${enc(pkg)}` : "";
    return (await this.call<{ recipes?: HookRecipe[] }>("GET", `/v1/phone/recipes${q}`)).recipes ?? [];
  }

  /** Saves a hook as a recipe Diablo can run; answers the recipe's name. */
  async addHookRecipe(body: HookRecipeBody): Promise<string> {
    return (await this.call<{ name: string }>("POST", "/v1/phone/recipes", body)).name;
  }

  async removeHookRecipe(name: string): Promise<void> {
    await this.call("DELETE", `/v1/phone/recipes/${enc(name)}`);
  }

  async stopTurn(section: string): Promise<boolean> {
    return (await this.call<{ stopped?: boolean }>("POST", "/v1/turns/stop", { section })).stopped ?? false;
  }

  /** Questions that still wait, newest first; with `states`, the ones in those states instead. */
  async questions(states?: string[]): Promise<Question[]> {
    const q = states?.length ? `?state=${enc(states.join(","))}` : "";
    return (await this.call<{ questions?: Question[] }>("GET", `/v1/questions${q}`)).questions ?? [];
  }

  /** Answers a question and waits for the turn it starts, like chat. `always` is an approval's Always. */
  async answer(id: string, answer: { choices?: number[]; text?: string; always?: boolean }, clientId: string, source: string, aloud = false): Promise<ChatReply> {
    const out = await this.call<Partial<ChatReply>>(
      "POST",
      `/v1/questions/${enc(id)}/answer`,
      { choices: answer.choices ?? [], text: answer.text ?? "", source, client_id: clientId, ...(answer.always ? { always: true } : {}), ...(aloud ? { aloud: true } : {}) },
      { timeoutMs: LONG },
    );
    return { reply: out.reply ?? "", id: out.id ?? 0, user_id: out.user_id ?? 0, section: out.section ?? "", objects: out.objects ?? [], answered: out.answered, persona: out.persona };
  }

  /** His standing approvals, newest first. */
  async rules(): Promise<ApprovalRule[]> {
    return (await this.call<{ rules?: ApprovalRule[] }>("GET", "/v1/approvals/rules")).rules ?? [];
  }

  /** Stops a standing approval; the next approval it covered asks him again. */
  async revokeRule(id: number): Promise<void> {
    await this.call("DELETE", `/v1/approvals/rules/${id}`);
  }

  async tasks(): Promise<Task[]> {
    return (await this.call<{ tasks?: Task[] }>("GET", "/v1/tasks")).tasks ?? [];
  }

  async needs(): Promise<Need[] | null> {
    try {
      return (await this.call<{ needs?: Need[] }>("GET", "/v1/needs")).needs ?? [];
    } catch (error) {
      if (error instanceof HubError && error.status === 404) return null;
      throw error;
    }
  }

  async dismissTask(id: string): Promise<void> {
    await this.call("POST", `/v1/tasks/${enc(id)}/dismiss`);
  }

  async taskSeen(id: string): Promise<void> {
    await this.call("POST", `/v1/tasks/${enc(id)}/seen`);
  }

  /** What the room camera is doing. */
  camera(): Promise<CameraStatus> {
    return this.call("GET", "/v1/camera", undefined, { timeoutMs: 6000 });
  }

  /** Turns the room camera on or off on its box; off keeps it dark until turned on again. */
  cameraPower(on: boolean): Promise<CameraStatus> {
    return this.call("POST", "/v1/camera/power", { on }, { timeoutMs: 6000 });
  }

  /**
   * The live picture: a multipart stream of JPEGs, each with what the detector saw riding in its
   * X-Vision header (docs/camera.md). Read with a fetch whose body streams.
   */
  cameraStream(): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/camera/stream`, headers: this.headers(true) };
  }

  /** Takes the page of a conversation in Diablo's browser into his hands, at the size it is shown at. */
  webTake(conv: string, width: number, height: number): Promise<WebView> {
    return this.call("POST", "/v1/browser/live/take", { conv, width, height }, { timeoutMs: 45_000 });
  }

  webTouch(conv: string, hold: string, touch: WebTouch): Promise<WebView> {
    return this.call("POST", "/v1/browser/live/touch", { conv, hold, ...touch }, { timeoutMs: 45_000 });
  }

  async webDone(conv: string, hold: string): Promise<void> {
    await this.call("POST", "/v1/browser/live/done", { conv, hold }, { timeoutMs: 45_000 });
  }

  /** The page as a multipart stream of JPEGs, with a WebView in JSON whenever that changed, read with a fetch whose body streams. */
  webStream(conv: string, hold: string): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/browser/live?conv=${enc(conv)}&hold=${enc(hold)}`, headers: this.headers(true) };
  }

  async talkEntries(): Promise<TalkEntry[]> {
    return (await this.call<{ dialogues?: TalkEntry[] }>("GET", "/v1/dialogues?limit=10")).dialogues ?? [];
  }

  talk(id: string): Promise<Talk> {
    return this.call("GET", `/v1/dialogues/${enc(id)}`);
  }

  async sayInTalk(id: string, text: string, clientId: string): Promise<void> {
    await this.call("POST", `/v1/dialogues/${enc(id)}/say`, { text, client_id: clientId });
  }

  async endTalk(id: string): Promise<void> {
    await this.call("POST", `/v1/dialogues/${enc(id)}/hang-up`);
  }

  async reminders(): Promise<Reminder[]> {
    return (await this.call<{ reminders?: Reminder[] }>("GET", "/v1/reminders")).reminders ?? [];
  }

  /** What he ate today on the hub, and the last health report his phone sent. */
  async activity(): Promise<{ eaten_kcal: number; meals: number }> {
    const out = await this.call<{ eaten_kcal?: number; meals?: number }>("GET", "/v1/activity");
    return { eaten_kcal: out.eaten_kcal ?? 0, meals: out.meals ?? 0 };
  }

  async nextTrip(): Promise<Trip | null> {
    return (await this.call<{ trip?: Trip | null }>("GET", "/v1/flights/next")).trip ?? null;
  }

  usage(days: number): Promise<unknown> {
    return this.call("GET", `/v1/usage?days=${days}`, undefined, { timeoutMs: USAGE });
  }

  async setUsageLeft(service: string, value: number | null): Promise<void> {
    await this.call(value === null ? "DELETE" : "PUT", `/v1/usage/left/${enc(service)}`, value === null ? undefined : { value });
  }

  async checkUsage(service: string): Promise<void> {
    await this.call("POST", `/v1/usage/check/${enc(service)}`, undefined, { timeoutMs: USAGE });
  }

  async furigana(texts: string[]): Promise<[string, string][][] | null> {
    try {
      const out = await this.call<{ ok?: boolean; ruby?: [string, string][][] }>("POST", "/v1/furigana", { texts });
      if (out.ok === false) return null;
      return texts.map((_, i) => (Array.isArray(out.ruby?.[i]) ? out.ruby[i] : []));
    } catch (error) {
      if (error instanceof HubError && error.status === 404) return null;
      throw error;
    }
  }

  /** The Japanese practice session, read by readPractice(). */
  practice(): Promise<unknown> {
    return this.call("GET", "/v1/coach");
  }

  /** His Japanese words by colour, read by readWords(). */
  practiceWords(): Promise<unknown> {
    return this.call("GET", "/v1/coach/words");
  }

  async startPractice(persona?: string | null): Promise<{ reply: string; persona: string | null }> {
    const out = await this.call<{ reply?: unknown; persona?: unknown }>("POST", "/v1/coach/start", persona ? { persona } : {});
    return { reply: typeof out.reply === "string" ? out.reply : "", persona: typeof out.persona === "string" ? out.persona : null };
  }

  async stopPractice(): Promise<void> {
    await this.call("POST", "/v1/coach/stop");
  }

  /** An answer to the open practice question, typed or said. other is true when the line is not practice, so it belongs in the chat; reply is what the coach says back. spoken says what heard a line he said, for the hub's log. */
  async answerPractice(text: string, item: string, clientId: string, source: string, spoken?: Spoken | null): Promise<{ other: boolean; reply: string; persona: string | null }> {
    const timed = spoken ? { spoken: { by: spoken.by, words_ms: spoken.wordsMs, sent_ms: Math.max(spoken.wordsMs, Date.now() - spoken.ended) } } : {};
    const out = await this.call<{ other?: boolean; reply?: unknown; persona?: unknown }>("POST", "/v1/coach/answer", { text, item, client_id: clientId, source, ...timed }, { timeoutMs: PRACTICE });
    return { other: out.other === true, reply: typeof out.reply === "string" ? out.reply : "", persona: typeof out.persona === "string" ? out.persona : null };
  }

  /** The words of each Japanese text, or null from a hub that cannot cut them. */
  async japaneseWords(texts: string[]): Promise<unknown[] | null> {
    try {
      const out = await this.call<{ ok?: boolean; words?: unknown[] }>("POST", "/v1/japanese/words", { texts });
      return out.ok === false || !Array.isArray(out.words) ? null : out.words;
    } catch (error) {
      if (error instanceof HubError && error.status === 404) return null;
      throw error;
    }
  }

  /** What the hub knows of one word: its meaning and pitch accent, each empty when it does not know. */
  japaneseWord(surface: string, reading: string, lemma: string): Promise<unknown> {
    return this.call("POST", "/v1/japanese/word", { surface, reading, lemma });
  }

  /** The practice settings with what each can be, read by readPracticeSettings(). */
  practiceSettings(): Promise<unknown> {
    return this.call("GET", "/v1/coach/settings");
  }

  /** Changes some of the practice settings; the hub answers with all of them. */
  setPracticeSettings(change: Record<string, unknown>): Promise<unknown> {
    return this.call("PUT", "/v1/coach/settings", change);
  }

  /** Puts a word met elsewhere into practice, as a new word. */
  async addPracticeWord(word: string, reading: string, meaning: string): Promise<boolean> {
    const out = await this.call<{ ok?: boolean }>("POST", "/v1/coach/words/add", { word, reading, meaning });
    return out.ok !== false;
  }

  /** A practice recording as a wav: the model reading of a line or his own try (GET /v1/coach/model|take/{key}), cut to one mora when given. */
  practiceClip(which: "model" | "take", key: string, mora?: number): Promise<ArrayBuffer> {
    return this.recording(`/v1/coach/${which}/${enc(key)}${mora == null ? "" : `?mora=${mora}`}`);
  }

  /** The recording at a path the hub gave, such as that of a word or an example, as a wav. */
  async recording(path: string): Promise<ArrayBuffer> {
    const response = await this.fetchFn(`${this.base}${path}`, { headers: this.headers(true, false) });
    if (!response.ok) throw new HubError(response.status, `recording ${response.status}`);
    return response.arrayBuffer();
  }

  /** A line in the voice of a persona, as a wav. */
  async speech(text: string, persona: string | null): Promise<ArrayBuffer> {
    const response = await this.fetchFn(`${this.base}/v1/speech`, {
      method: "POST",
      headers: this.headers(true, true),
      body: JSON.stringify({ text, ...(persona ? { persona } : {}) }),
    });
    if (!response.ok) throw new HubError(response.status, `speech ${response.status}`);
    return response.arrayBuffer();
  }

  /** What a recording says, written down by the hub, which also keeps the clip for the pitch check while a practice question is open. */
  async transcribe(wav: ArrayBuffer): Promise<string> {
    const out = await this.call<{ text?: unknown }>("POST", "/v1/stt", undefined, { timeoutMs: 60_000, raw: { type: "audio/wav", bytes: wav }, headers: { "X-Filename": "answer.wav", "X-Stt-For": "phone" } });
    return typeof out.text === "string" ? out.text.trim() : "";
  }

  async setting(key: string): Promise<string | null> {
    const out = await this.call<{ value?: unknown }>("GET", `/v1/settings/${enc(key)}`);
    return typeof out.value === "string" ? out.value : out.value == null ? null : String(out.value);
  }

  async setSetting(key: string, value: string): Promise<void> {
    await this.call("PUT", `/v1/settings/${enc(key)}`, { value });
  }

  /** How busy the hub's box is. Cheap: no turn, no model call. */
  load(): Promise<LoadSnapshot> {
    return this.call("GET", "/v1/load", undefined, { timeoutMs: 5000 });
  }

  async turns(): Promise<LiveTurn[]> {
    try {
      return (await this.call<{ turns?: LiveTurn[] }>("GET", "/v1/turns")).turns ?? [];
    } catch (error) {
      if (error instanceof HubError && error.status === 404) return [];
      throw error;
    }
  }

  async busy(): Promise<BusyTurn[]> {
    return (await this.call<{ turns?: BusyTurn[] }>("GET", "/v1/busy")).turns ?? [];
  }

  async facts(q = "", limit = 100): Promise<Fact[]> {
    const query = new URLSearchParams({ limit: String(limit) });
    if (q) query.set("q", q);
    return (await this.call<{ facts?: Fact[] }>("GET", `/v1/facts?${query}`)).facts ?? [];
  }

  /** His memory by stage, searched on the hub when `q` is given. */
  memory(q = "", limit = 500): Promise<MemoryPage> {
    const query = new URLSearchParams({ limit: String(limit) });
    if (q) query.set("q", q);
    return this.call("GET", `/v1/memory?${query}`);
  }

  async fact(id: number): Promise<{ fact: FactDetail; reasons: Reason[] }> {
    const out = await this.call<{ fact: FactDetail; reasons?: Reason[] }>("GET", `/v1/facts/${id}`);
    return { fact: out.fact, reasons: out.reasons ?? [] };
  }

  async editFact(id: number, text: string): Promise<MemoryFact> {
    return (await this.call<{ fact: MemoryFact }>("PATCH", `/v1/facts/${id}`, { text })).fact;
  }

  async forgetFact(id: number, reason: string): Promise<MemoryFact> {
    return (await this.call<{ fact: MemoryFact }>("POST", `/v1/facts/${id}/forget`, { reason })).fact;
  }

  async restoreFact(id: number): Promise<MemoryFact> {
    return (await this.call<{ fact: MemoryFact }>("POST", `/v1/facts/${id}/restore`)).fact;
  }

  async confirmFact(id: number): Promise<MemoryFact> {
    return (await this.call<{ fact: MemoryFact }>("POST", `/v1/facts/${id}/confirm`)).fact;
  }

  exportMemory(): Promise<MemoryExport> {
    return this.call("GET", "/v1/memory/export");
  }

  async panel(section: string): Promise<Block[]> {
    return (await this.call<{ objects?: Block[] }>("GET", `/v1/sections/${enc(section)}/panel`)).objects ?? [];
  }

  /** Runs a tap from a panel or a reply. `chat` is a line it turned out to be, for this app to send. */
  async act(act: Record<string, unknown>, section: string, timeoutMs?: number): Promise<Acted> {
    const out = await this.call<{ message?: string; panel?: { objects?: Block[] }; chat?: unknown }>("POST", "/v1/act", { ...act, section }, { timeoutMs });
    return { message: out.message ?? "", panel: out.panel?.objects ?? null, chat: readChatLine(out.chat) };
  }

  /**
   * What is on the stored photos of one meal, as a draft to correct; nothing is logged yet. `file` is for a hub
   * from before several photos, which looks at the first.
   */
  async mealPhoto(files: string[], note = ""): Promise<unknown> {
    const body = { file: files[0], files, ...(note.trim() ? { note: note.trim() } : null) };
    return (await this.call<{ draft?: unknown }>("POST", "/v1/meals/photo", body, { timeoutMs: MEAL_PHOTO })).draft ?? null;
  }

  /** The parts of the hub, each with whether it is on. */
  components(): Promise<unknown> {
    return this.call("GET", "/v1/components");
  }

  /** The product behind a scanned or typed code. */
  scanProduct(text: string, kind: string): Promise<unknown> {
    return this.call("POST", "/v1/products/scan", { text, kind }, { timeoutMs: PRODUCT });
  }

  /** What a stored photo of a nutrition label says, to check; nothing is kept yet. `code` is the product just scanned. */
  productLabel(file: string, code: string | null): Promise<unknown> {
    return this.call("POST", "/v1/products/label", { file, ...(code ? { code } : null) }, { timeoutMs: MEAL_PHOTO });
  }

  async saveProduct(product: Record<string, unknown>): Promise<unknown> {
    return (await this.call<{ product?: unknown }>("POST", "/v1/products", product)).product ?? null;
  }

  /** Logs what he ate of a product. The same client id twice logs once. */
  async logProduct(id: number, amount: number, unit: string, clientId: string): Promise<void> {
    await this.call("POST", `/v1/products/${id}/log`, { amount, unit, client_id: clientId, source: "app" }, { timeoutMs: PRODUCT });
  }

  /** The food log by day, from since to until, with the entries of one day, or the averages from one day on. Dates are YYYY-MM-DD. */
  mealDays(since: string, until: string, { detail, average }: { detail?: string; average?: string } = {}): Promise<unknown> {
    return this.call("GET", `/v1/meals/days?since=${enc(since)}&until=${enc(until)}${detail ? `&detail=${enc(detail)}` : ""}${average ? `&average=${enc(average)}` : ""}`);
  }

  /** One daily target with why it is what it is and the foods that gave the most of it from since to until. */
  mealGoal(key: string, since: string, until: string): Promise<unknown> {
    return this.call("GET", `/v1/meals/goal?key=${enc(key)}&since=${enc(since)}&until=${enc(until)}`);
  }

  /** The training log by day, from since to until. */
  workoutDays(since: string, until: string): Promise<unknown> {
    return this.call("GET", `/v1/workout/days?since=${enc(since)}&until=${enc(until)}`);
  }

  /** How many meals have gone to and come from Health Connect. */
  mealSync(): Promise<unknown> {
    return this.call("GET", "/v1/health/meals");
  }

  /** Stores one file on the hub; a message then names it by its id. */
  upload(name: string, type: string, bytes: BodyInit, signal?: AbortSignal): Promise<Attached> {
    return this.call("POST", `/v1/files?name=${enc(name)}`, undefined, { timeoutMs: UPLOAD, raw: { type: type || "application/octet-stream", bytes }, signal });
  }

  /** A stored file, with the token header the hub wants. */
  file(id: string): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/files/${enc(id)}`, headers: this.headers(true) };
  }

  /** The newest build of this app the hub knows of, or null when there is none. */
  async appRelease(): Promise<AppRelease | null> {
    const out = await this.call<{ release?: AppRelease | null; changes?: AppRelease["changes"] }>("GET", "/v1/app/release", undefined, { timeoutMs: RELEASE });
    return out.release ? { ...out.release, changes: out.changes ?? [] } : null;
  }

  /** The APK of the release with `tag`, served by the hub, with the token header it wants. */
  apk(tag: string): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/app/apk/${enc(tag)}`, headers: this.headers(true) };
  }

  claudeAuth(): Promise<ClaudeAuth> {
    return this.call("GET", "/v1/claude/auth");
  }

  /** Starts a sign-in on the hub and answers the page to open. */
  async claudeLogin(): Promise<string> {
    return (await this.call<{ url?: string }>("POST", "/v1/claude/login", undefined, { timeoutMs: CLAUDE_LOGIN })).url ?? "";
  }

  /** Hands the hub the code the sign-in page showed; answers the sign-in as it stands after. */
  claudeCode(code: string): Promise<ClaudeAuth> {
    return this.call("POST", "/v1/claude/login/code", { code }, { timeoutMs: CLAUDE_CODE });
  }

  /**
   * Holds the event stream open until `signal` aborts or the hub closes it, calling `onEvent`
   * per event. Resolves when it ends and rejects on an HTTP error; the caller reconnects.
   */
  async events(onEvent: (event: HubEvent) => void, opts: { ping?: number; text?: boolean; signal?: AbortSignal; alive?: () => void } = {}): Promise<void> {
    const query = [opts.ping ? `ping=${opts.ping}` : "", opts.text ? "text=1" : ""].filter(Boolean).join("&");
    const response = await this.fetchFn(`${this.base}/v1/events${query ? `?${query}` : ""}`, {
      headers: this.headers(true),
      signal: opts.signal,
    });
    if (!response.ok) throw new HubError(response.status, `events ${response.status}`);
    opts.alive?.();
    const feed = sse(onEvent);
    if (!response.body) {
      feed(await response.text());
      return;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      // Keepalive comments count too: they are how a silent hub shows it is still there.
      opts.alive?.();
      feed(decoder.decode(value, { stream: true }));
    }
  }

  private headers(auth: boolean, json = false): Record<string, string> {
    const h: Record<string, string> = {};
    if (json) h["Content-Type"] = "application/json";
    if (auth && this.token) h[TOKEN_HEADER] = this.token;
    return h;
  }

  private async call<T>(method: string, path: string, body?: unknown, opts: { auth?: boolean; timeoutMs?: number; raw?: { type: string; bytes: BodyInit }; headers?: Record<string, string>; signal?: AbortSignal } = {}): Promise<T> {
    if (!this.current()) throw new HubError(0, GONE);
    const controller = new AbortController();
    opts.signal?.addEventListener("abort", () => controller.abort(), { once: true });
    const timer = setTimeout(() => controller.abort(), opts.timeoutMs ?? this.timeoutMs);
    let response: Response;
    let text: string;
    try {
      response = await this.fetchFn(`${this.base}${path}`, {
        method,
        headers: { ...this.headers(opts.auth !== false, body !== undefined), ...(opts.raw ? { "Content-Type": opts.raw.type } : null), ...opts.headers },
        body: opts.raw ? opts.raw.bytes : body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
      text = await response.text();
    } catch (e) {
      throw new HubError(0, controller.signal.aborted ? "the hub did not answer in time" : `cannot reach the hub: ${String(e)}`);
    } finally {
      clearTimeout(timer);
    }
    if (!this.current()) throw new HubError(0, GONE);
    if (!response.ok) throw new HubError(response.status, detail(text) ?? `the hub answered ${response.status}`);
    try {
      return (text ? JSON.parse(text) : {}) as T;
    } catch {
      throw new HubError(response.status, "the hub sent something that is not JSON");
    }
  }
}

const enc = encodeURIComponent;
const GONE = "the hub went away";

function detail(text: string): string | null {
  try {
    const d = JSON.parse(text).detail;
    return typeof d === "string" ? d : null;
  } catch {
    return null;
  }
}

/**
 * Turns chunks of a server-sent event stream into events. Chunks may split lines anywhere;
 * keepalive comments and lines that are not a JSON object with a `kind` are dropped.
 */
export function sse(onEvent: (event: HubEvent) => void): (chunk: string) => void {
  let pending = "";
  return (chunk) => {
    pending += chunk;
    for (let nl = pending.indexOf("\n"); nl >= 0; nl = pending.indexOf("\n")) {
      const line = pending.slice(0, nl).replace(/\r$/, "");
      pending = pending.slice(nl + 1);
      if (!line.startsWith("data:")) continue;
      try {
        const value = JSON.parse(line.slice(5).trim());
        if (value && typeof value === "object" && typeof value.kind === "string") onEvent(value);
      } catch {
        // not an event
      }
    }
  };
}
