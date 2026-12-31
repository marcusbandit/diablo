import type { CameraStatus } from "./camera";
import type { SaidHistory, SaidStanding, WordCard } from "./practice";
import type { Hook, NewOrder, Order, OrderList } from "./orders";
import type { ComingTimes, NewSchedule, Schedule, ScheduleChange, ScheduleList, ScheduleRun, WholeRun } from "./schedules";
import { sseParser } from "./sse";
import type { Artifact, ArtifactAbout, ArtifactHead, ArtifactListed } from "./artifacts";
import type { BrainChoices, BrainPart, BrainPatch, FallbackCase, Fallbacks, KeyRow, ModelInfo, SettingRow, SettingsInfo } from "./settings";
import type { ChatApp, ChatApps, ChatCode, ChatStep } from "./chats";
import type { BrowserKeep, BrowserLogin, BrowserTouch, BrowserVault, BrowserView, OwnBrowser } from "./browser";
import type { Calls, CallsChange, PhoneAccount, Talk } from "./calls";
import type { Meetings, MeetingsChange } from "./meetings";
import type { Online, OnlineLook } from "./online";
import type { Pictures, PicturesChange } from "./pictures";
import type { Agenda, CalendarAccount, Door, NewCalendarAccount } from "./calendars";
import type { Connection, ConnectionChange, ConnectionTool, Gate, NewConnection, SignInStart } from "./connections";
import type { PickedFile, SkillList, SkillLook, SkillText, WholeSkill } from "./skills";
import type { GroupRoom } from "./group";
import type {
  Block,
  BrainInfo,
  ChatReply,
  Device,
  Fact,
  Health,
  HistoryPage,
  HubEvent,
  LiveTurn,
  MemoryDetail,
  MemoryFact,
  MemoryPage,
  Pin,
  MemoryReason,
  Message,
  PairCode,
  Character,
  PairStatus,
  Paired,
  PartsShown,
  Pending,
  QueuedLine,
  Permission,
  PermissionPart,
  Section,
  StandingRule,
  Task,
  UploadedFile,
  UsageReport,
} from "./types";

export const TOKEN_HEADER = "X-Diablo-Token";

export class HubError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "HubError";
  }
}

/** The platform's fetch. React Native passes expo/fetch so the event stream can be read as it arrives. */
export type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

type Options = { fetch?: Fetch; timeoutMs?: number };

/** The hub gives the reminder service 30 s for each of the two steps of a change. Giving up sooner would call one failed that was made. */
const SCHEDULING = { timeoutMs: 65_000 };

/**
 * The hub's HTTP API for one hub base URL (`http://hubbox:8755`, or `""` for same origin on
 * the web). Every call except health and pairing needs a token.
 */
export class Hub {
  private readonly fetchFn: Fetch;
  private readonly timeoutMs: number;

  constructor(public readonly base: string, public token: string | null = null, options: Options = {}) {
    this.fetchFn = options.fetch ?? ((input, init) => fetch(input, init));
    this.timeoutMs = options.timeoutMs ?? 10_000;
  }

  withToken(token: string | null): Hub {
    return new Hub(this.base, token, { fetch: this.fetchFn, timeoutMs: this.timeoutMs });
  }

  /** Milliseconds the hub took to answer, or throws. */
  async ping(timeoutMs = 3000): Promise<number> {
    const started = Date.now();
    await this.request<Health>("GET", "/v1/health", undefined, { auth: false, timeoutMs });
    return Date.now() - started;
  }

  health(): Promise<Health> {
    return this.request("GET", "/v1/health", undefined, { auth: false });
  }

  /** With the token this device already has, so his own phone that pairs again stays his. */
  async pair(code: string, name: string): Promise<Paired> {
    const out = await this.request<{ token: string; device?: { id: number; name: string }; hub?: string }>(
      "POST",
      "/v1/pair",
      { code, name },
    );
    if (!out.token) throw new HubError(500, "the hub sent no token");
    return { token: out.token, deviceId: out.device?.id ?? 0, device: out.device?.name ?? name, hub: out.hub ?? "" };
  }

  /** Pairs a browser that reached the hub through the tailnet door, with no code. */
  async pairTailnet(name: string): Promise<Paired> {
    const out = await this.request<{ token: string; device?: { id: number; name: string }; hub?: string }>(
      "POST",
      "/v1/pair/tailnet",
      { name },
      { auth: false },
    );
    return { token: out.token, deviceId: out.device?.id ?? 0, device: out.device?.name ?? name, hub: out.hub ?? "" };
  }

  mintPairCode(): Promise<PairCode> {
    return this.request("POST", "/v1/pair/code");
  }

  pairStatus(code: string): Promise<PairStatus> {
    return this.request("GET", `/v1/pair/status?code=${encodeURIComponent(code)}`);
  }

  whoami(): Promise<{ master: boolean; device: { id: number; name: string; waits?: boolean } | null; hub: string; https?: string }> {
    return this.request("GET", "/v1/whoami");
  }

  async devices(): Promise<Device[]> {
    const out = await this.request<{ devices: Device[] }>("GET", "/v1/devices");
    return out.devices ?? [];
  }

  /** Task cards, newest activity first. */
  async tasks(): Promise<Task[]> {
    const out = await this.request<{ tasks: Task[] }>("GET", "/v1/tasks");
    return out.tasks ?? [];
  }

  async taskSeen(id: string): Promise<void> {
    await this.request("POST", `/v1/tasks/${encodeURIComponent(id)}/seen`);
  }

  /** Questions that still wait for an answer, on any channel. */
  async questions(): Promise<Pending[]> {
    const out = await this.request<{ questions: Pending[] }>("GET", "/v1/questions");
    return out.questions ?? [];
  }

  schedules(): Promise<ScheduleList> {
    return this.request("GET", "/v1/schedules");
  }

  addSchedule(made: NewSchedule): Promise<{ schedule: Schedule }> {
    return this.request("POST", "/v1/schedules", made, SCHEDULING);
  }

  changeSchedule(id: number, change: ScheduleChange): Promise<{ schedule: Schedule }> {
    return this.request("PATCH", `/v1/schedules/${id}`, change, SCHEDULING);
  }

  actOnSchedule(id: number, act: "pause" | "resume" | "run" | "delete"): Promise<{ schedule: Schedule }> {
    return act === "delete" ? this.request("DELETE", `/v1/schedules/${id}`, undefined, SCHEDULING) : this.request("POST", `/v1/schedules/${id}/${act}`, undefined, SCHEDULING);
  }

  /** The next times a time and a cadence come to, or a change of schedule `id`. Nothing is stored; 400 says why they do not fit. */
  comingTimes(due: string, repeat: string, count = 3, id?: number): Promise<ComingTimes> {
    return this.request("GET", `/v1/schedules/when?${new URLSearchParams({ due, repeat, count: String(count), ...(id === undefined ? {} : { id: String(id) }) })}`);
  }

  /** Runs, newest first; before is the due time of the last one already read. */
  async scheduleRuns(opts: { schedule?: number; before?: number; limit?: number } = {}): Promise<ScheduleRun[]> {
    const asked = Object.entries(opts).filter(([, value]) => value !== undefined);
    const out = await this.request<{ runs: ScheduleRun[] }>("GET", `/v1/schedules/runs?${new URLSearchParams(asked.map(([k, v]) => [k, String(v)]))}`);
    return out.runs ?? [];
  }

  async scheduleRun(id: string): Promise<WholeRun> {
    return (await this.request<{ run: WholeRun }>("GET", `/v1/schedules/runs/${encodeURIComponent(id)}`)).run;
  }

  orders(): Promise<OrderList> {
    return this.request("GET", "/v1/orders");
  }

  addOrder(made: NewOrder): Promise<{ order: Order }> {
    return this.request("POST", "/v1/orders", made);
  }

  changeOrder(id: number, change: Partial<NewOrder>): Promise<{ order: Order }> {
    return this.request("PATCH", `/v1/orders/${id}`, change);
  }

  actOnOrder(id: number, act: "pause" | "resume" | "try" | "delete"): Promise<{ order: Order }> {
    return act === "delete" ? this.request("DELETE", `/v1/orders/${id}`) : this.request("POST", `/v1/orders/${id}/${act}`);
  }

  async orderRuns(id: number, limit = 10): Promise<ScheduleRun[]> {
    return (await this.request<{ runs: ScheduleRun[] }>("GET", `/v1/orders/${id}/runs?limit=${limit}`)).runs;
  }

  /** Makes a waiting device his. Only a device that already is may say so. */
  async approveDevice(id: number): Promise<void> {
    await this.request("POST", `/v1/devices/${id}/approve`);
  }

  /** The web addresses that can start a standing order, with their latest calls. The addresses themselves stay with the hub. */
  async hooks(): Promise<Hook[]> {
    return (await this.request<{ hooks: Hook[] }>("GET", "/v1/hooks")).hooks;
  }

  addHook(name: string): Promise<unknown> {
    return this.request("POST", "/v1/hooks", { name });
  }

  /** The whole address, secret and all, for him to copy. */
  async hookAddress(id: number): Promise<string> {
    return (await this.request<{ address: string }>("GET", `/v1/hooks/${id}/address`)).address;
  }

  /** The key its calls are signed with, "" to take any call. */
  signHook(id: number, key: string): Promise<unknown> {
    return this.request("PUT", `/v1/hooks/${id}/key`, { key });
  }

  testHook(id: number): Promise<unknown> {
    return this.request("POST", `/v1/hooks/${id}/test`);
  }

  deleteHook(id: number): Promise<unknown> {
    return this.request("DELETE", `/v1/hooks/${id}`);
  }

  async revokeDevice(id: number): Promise<void> {
    await this.request("DELETE", `/v1/devices/${id}`);
  }

  character(): Promise<Character> {
    return this.request("GET", "/v1/character");
  }

  /** Only a paired device may save it; the machine token gets 403. */
  saveCharacter(text: string): Promise<Character> {
    return this.request("PUT", "/v1/character", { text });
  }

  async sections(): Promise<Section[]> {
    const out = await this.request<{ sections: Section[] }>("GET", "/v1/sections");
    return out.sections ?? [];
  }

  /** The ids of the hub's components that have a place in the app (docs/components.md). */
  async shownComponents(): Promise<string[]> {
    return (await this.partsShown()).shown;
  }

  /** The same with the pages those components add to the menu. */
  async partsShown(): Promise<PartsShown> {
    const { shown = [], screens = [] } = await this.request<Partial<PartsShown>>("GET", "/v1/components");
    return { shown, screens };
  }

  async putSections(sections: Section[]): Promise<Section[]> {
    const out = await this.request<{ sections: Section[] }>("PUT", "/v1/sections", { sections });
    return out.sections ?? [];
  }

  /** Oldest first. `after` asks for newer than that id, `before` pages backwards. */
  async messages(section: string, page: { after?: number; before?: number; limit?: number } = {}): Promise<Message[]> {
    const q = new URLSearchParams();
    if (page.after != null) q.set("after", String(page.after));
    if (page.before != null) q.set("before", String(page.before));
    q.set("limit", String(page.limit ?? 200));
    const out = await this.request<{ messages: Message[] }>("GET", `/v1/sections/${encodeURIComponent(section)}/messages?${q}`);
    return out.messages ?? [];
  }

  /** The messages he pinned, the newest pin first, in one room or in all. */
  async pins(section = ""): Promise<Pin[]> {
    return (await this.request<{ pins?: Pin[] }>("GET", `/v1/pins?section=${encodeURIComponent(section)}`)).pins ?? [];
  }

  async pin(id: number, on: boolean): Promise<void> {
    await this.request(on ? "PUT" : "DELETE", `/v1/pins/${id}`);
  }

  /** The newest message he has read in each section, on any device. A section nobody has read is left out. */
  async readMarks(): Promise<Record<string, number>> {
    return (await this.request<{ read?: Record<string, number> }>("GET", "/v1/read")).read ?? {};
  }

  async markRead(section: string, id: number): Promise<void> {
    await this.request("POST", "/v1/read", { section, id });
  }

  /** Everything said on every channel, one page oldest first; `before` pages back from an id. */
  history(ask: { q?: string; before?: number; limit?: number; channel?: string; persona?: string; section?: string } = {}): Promise<HistoryPage> {
    const q = new URLSearchParams();
    for (const [name, value] of Object.entries(ask)) if (value) q.set(name, String(value));
    return this.request("GET", `/v1/history?${q}`, undefined, { timeoutMs: 20_000 });
  }

  async panel(section: string): Promise<Block[]> {
    const out = await this.request<{ objects?: Block[] }>("GET", `/v1/sections/${encodeURIComponent(section)}/panel`);
    return out.objects ?? [];
  }

  /** Runs a tap from a panel or a reply. */
  async act(act: Record<string, unknown>, section: string): Promise<{ message: string; panel: Block[] | null }> {
    const out = await this.request<{ message?: string; panel?: { objects?: Block[] } }>("POST", "/v1/act", { ...act, section });
    return { message: out.message ?? "done", panel: out.panel?.objects ?? null };
  }

  /** One turn. clientId makes a retry safe: the hub never runs the same id twice. */
  async chat(
    section: string,
    text: string,
    clientId: string,
    source: string,
    extra: { edits?: number; regenerates?: number; reply_to?: number; attachments?: string[]; artifact?: ArtifactAbout } = {},
  ): Promise<ChatReply> {
    const out = await this.request<{
      reply?: string;
      id?: number;
      user_id?: number;
      section?: string;
      objects?: Block[];
      threads?: { id: string; title: string }[];
    }>("POST", "/v1/chat", { text, section, source, client_id: clientId, ...extra }, { timeoutMs: 10 * 60_000 });
    return {
      reply: out.reply ?? "",
      id: out.id ?? 0,
      userId: out.user_id ?? 0,
      section: out.section ?? section,
      objects: out.objects ?? [],
      threads: out.threads ?? [],
    };
  }

  /** What Diablo made that is kept (docs/artifacts.md): pinned first, then the one written last. */
  async artifacts(ask: { q?: string; deleted?: boolean; kind?: string; limit?: number } = {}): Promise<{ artifacts: ArtifactListed[]; more: boolean }> {
    const q = new URLSearchParams({ q: ask.q ?? "", deleted: String(ask.deleted ?? false), kind: ask.kind ?? "", limit: String(ask.limit ?? 500) });
    const out = await this.request<{ artifacts?: ArtifactListed[]; more?: boolean }>("GET", `/v1/artifacts?${q}`);
    return { artifacts: out.artifacts ?? [], more: out.more ?? false };
  }

  /** One artifact with the content of its newest version, or of the one asked for. */
  artifact(id: string, version?: number): Promise<Artifact> {
    return this.request("GET", `/v1/artifacts/${encodeURIComponent(id)}${version ? `?version=${version}` : ""}`);
  }

  changeArtifact(id: string, change: { title?: string; pinned?: boolean; deleted?: boolean }): Promise<ArtifactHead> {
    return this.request("PATCH", `/v1/artifacts/${encodeURIComponent(id)}`, change);
  }

  /** Makes an old version the newest again, as a new version. 409 when `base` is not the newest any more. */
  restoreArtifact(id: string, version: number, base: number): Promise<ArtifactHead> {
    return this.request("POST", `/v1/artifacts/${encodeURIComponent(id)}/restore`, { version, base_version: base });
  }

  async facts(q = "", limit = 200): Promise<Fact[]> {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    params.set("limit", String(limit));
    const out = await this.request<{ facts: Fact[] }>("GET", `/v1/facts?${params}`);
    return out.facts ?? [];
  }

  async addFact(text: string, tags: string[] = []): Promise<{ id: number }> {
    return this.request("POST", "/v1/facts", { text, tags });
  }

  /** Every fact by how sure he is of it, the forgotten ones last. */
  memory(q = "", limit?: number): Promise<MemoryPage> {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (limit) params.set("limit", String(limit));
    return this.request("GET", `/v1/memory?${params}`);
  }

  exportMemory(): Promise<{ markdown: string; filename: string; count: number }> {
    return this.request("GET", "/v1/memory/export");
  }

  fact(id: number): Promise<{ fact: MemoryDetail; reasons: MemoryReason[] }> {
    return this.request("GET", `/v1/facts/${id}`);
  }

  async editFact(id: number, text: string, tags?: string[]): Promise<MemoryFact> {
    return (await this.request<{ fact: MemoryFact }>("PATCH", `/v1/facts/${id}`, { text, tags })).fact;
  }

  /** Forgetting keeps the fact with why, so restore brings it back. */
  async changeFact(id: number, change: "forget" | "restore" | "confirm", reason?: string): Promise<MemoryFact> {
    return (await this.request<{ fact: MemoryFact }>("POST", `/v1/facts/${id}/${change}`, reason ? { reason } : {})).fact;
  }

  async permissions(): Promise<PermissionPart[]> {
    return (await this.request<{ parts: PermissionPart[] }>("GET", "/v1/permissions")).parts ?? [];
  }

  async permit(tool: string, gate: Permission): Promise<PermissionPart[]> {
    return (await this.request<{ parts: PermissionPart[] }>("PUT", `/v1/permissions/${encodeURIComponent(tool)}`, { gate })).parts ?? [];
  }

  async standingRules(): Promise<StandingRule[]> {
    return (await this.request<{ rules: StandingRule[] }>("GET", "/v1/approvals/rules")).rules ?? [];
  }

  async revokeRule(id: number): Promise<void> {
    await this.request("DELETE", `/v1/approvals/rules/${id}`);
  }

  /** How he says each word of Japanese he has practised. */
  async said(): Promise<Record<string, SaidStanding>> {
    const out = await this.request<{ said?: Record<string, SaidStanding> }>("GET", "/v1/coach/words");
    return out.said ?? {};
  }

  /** Every time he said a word, newest last, with the drawing of each. */
  async saidHistory(word: string): Promise<SaidHistory> {
    return this.request("GET", `/v1/coach/said?word=${encodeURIComponent(word)}`);
  }

  /** The checked sentences of a word and the paths of its recordings, or null from a hub that has none yet. */
  async wordCard(word: string): Promise<WordCard | null> {
    return this.request<WordCard>("GET", `/v1/coach/examples?word=${encodeURIComponent(word)}`).catch((e) => {
      if (e instanceof HubError && e.status === 404) return null;
      throw e;
    });
  }

  /** A recording at a path the hub gave. */
  async clip(path: string): Promise<Blob> {
    const response = await this.fetchFn(`${this.base}${path}`, { headers: this.headers(false, true) });
    if (!response.ok) throw new HubError(response.status, `${response.status}`);
    return response.blob();
  }

  async usage(since?: number): Promise<UsageReport> {
    const q = since != null ? `?since=${encodeURIComponent(String(since))}` : "";
    return this.request("GET", `/v1/usage${q}`, undefined, { timeoutMs: 25_000 });
  }

  async setUsageLeft(service: string, value: number | null): Promise<void> {
    const path = `/v1/usage/left/${encodeURIComponent(service)}`;
    await this.request(value === null ? "DELETE" : "PUT", path, value === null ? undefined : { value });
  }

  async checkUsage(service: string): Promise<void> {
    await this.request("POST", `/v1/usage/check/${encodeURIComponent(service)}`, undefined, { timeoutMs: 25_000 });
  }

  async brain(): Promise<BrainInfo> {
    return this.request("GET", "/v1/brain");
  }

  /** Counts from the next message. A provider's model has to answer once first. The hub waits up to 60 s for each of
   * three tries and stores what it took even after a client left, so this waits longer than the hub does. */
  async setBrain(patch: BrainPatch): Promise<BrainInfo> {
    return this.request("PUT", "/v1/brain", patch, { timeoutMs: 210_000 });
  }

  async brainModels(from: string, refresh = false): Promise<ModelInfo[]> {
    const path = `/v1/brain/models/${encodeURIComponent(from)}${refresh ? "?refresh=true" : ""}`;
    return (await this.request<{ models: ModelInfo[] }>("GET", path, undefined, { timeoutMs: 30_000 })).models;
  }

  brainChoices(): Promise<BrainChoices> {
    return this.request("GET", "/v1/brain/choices");
  }

  /** A part's own model and level; without a model it goes back to its default. */
  setBrainPart(id: string, pick: { model?: string; effort?: string }): Promise<BrainPart> {
    return this.request("PUT", `/v1/brain/parts/${encodeURIComponent(id)}`, pick);
  }

  async setFallback(when: FallbackCase, pick: { interface?: string; model?: string }): Promise<Fallbacks> {
    const out = await this.request<{ fallbacks: Fallbacks }>("PUT", `/v1/brain/fallbacks/${when}`, pick, { timeoutMs: 210_000 });
    return out.fallbacks;
  }

  settingsInfo(): Promise<SettingsInfo> {
    return this.request("GET", "/v1/settings-info");
  }

  saveSetting(key: string, value: string): Promise<SettingRow> {
    return this.request("PUT", `/v1/settings-info/${encodeURIComponent(key)}`, { value });
  }

  async keys(): Promise<KeyRow[]> {
    return (await this.request<{ keys: KeyRow[] }>("GET", "/v1/keys")).keys;
  }

  /** Tries a key on its service and stores it only when the service takes it. */
  async saveKey(id: string, typed: { key?: string; address?: string; new?: boolean }): Promise<KeyRow[]> {
    return (await this.request<{ keys: KeyRow[] }>("PUT", `/v1/keys/${encodeURIComponent(id)}`, typed, { timeoutMs: 30_000 })).keys;
  }

  async removeKey(id: string): Promise<KeyRow[]> {
    return (await this.request<{ keys: KeyRow[] }>("DELETE", `/v1/keys/${encodeURIComponent(id)}`)).keys;
  }

  async chatApps(): Promise<ChatApp[]> {
    return (await this.request<{ apps: ChatApp[] }>("GET", "/v1/chatapps")).apps;
  }

  setUpChatApp(id: string, values: Record<string, string>): Promise<ChatApps> {
    return this.request("POST", `/v1/chatapps/${encodeURIComponent(id)}`, { values }, { timeoutMs: 45_000 });
  }

  /** Tries what he typed so far. The steps as they are from here on. */
  async checkChatApp(id: string, values: Record<string, string>): Promise<ChatStep[]> {
    return (await this.request<{ steps: ChatStep[] }>("POST", `/v1/chatapps/${encodeURIComponent(id)}/check`, { values }, { timeoutMs: 45_000 })).steps;
  }

  /** A code he sends the bot, so it knows his account. */
  chatCode(id: string): Promise<ChatCode> {
    return this.request("POST", `/v1/chatapps/${encodeURIComponent(id)}/code`);
  }

  leaveChatApp(id: string): Promise<ChatApps> {
    return this.request("DELETE", `/v1/chatapps/${encodeURIComponent(id)}`);
  }

  calendars(): Promise<CalendarAccount[]> {
    return this.planned("GET", "");
  }

  private async planned(method: string, path: string, body?: unknown): Promise<CalendarAccount[]> {
    return (await this.request<{ accounts: CalendarAccount[] }>(method, `/v1/calendars${path}`, body, { timeoutMs: 120_000 })).accounts;
  }

  /** What is planned from today on, his calendars and what the hub keeps itself in one. */
  agenda(days = 7): Promise<Agenda> {
    return this.request("GET", `/v1/calendars/agenda?days=${days}`);
  }

  /** The hub reads the account before it keeps anything. */
  addCalendars(account: NewCalendarAccount): Promise<CalendarAccount[]> {
    return this.planned("POST", "", account);
  }

  removeCalendars(id: string): Promise<CalendarAccount[]> {
    return this.planned("DELETE", `/${encodeURIComponent(id)}`);
  }

  checkCalendars(id: string): Promise<CalendarAccount[]> {
    return this.planned("POST", `/${encodeURIComponent(id)}/check`);
  }

  changeCalendar(account: string, id: number, change: { shown?: boolean; color?: string }): Promise<CalendarAccount[]> {
    return this.planned("PATCH", `/${encodeURIComponent(account)}/${id}`, change);
  }

  /** `page` is the origin the app is open at. */
  calendarDoors(page: string): Promise<Record<"google" | "outlook", Door>> {
    return this.request("GET", `/v1/calendars/doors?page=${encodeURIComponent(page)}`);
  }

  /** Without a `client` the app he made before is used, and with an `id` he signs in again to that account. */
  signInCalendars(about: { kind: "google" | "outlook"; page: string; id?: string; client?: string; secret?: string }): Promise<SignInStart> {
    return this.request("POST", "/v1/calendars/sign-in", about);
  }

  endCalendarSignIn(address: string): Promise<CalendarAccount[]> {
    return this.planned("POST", "/signed-in", { address });
  }

  online(): Promise<Online> {
    return this.request("GET", "/v1/publish");
  }

  /** The hub tries the token at the host before it keeps it. */
  connectHost(token: string): Promise<Online> {
    return this.request("POST", "/v1/publish/connect", { token });
  }

  /** `leave` says that the pages that are online may stay there. */
  disconnectHost(leave: boolean): Promise<Online> {
    return this.request("POST", "/v1/publish/disconnect", { leave });
  }

  onlineLook(artifact: string, version?: number): Promise<OnlineLook> {
    return this.request("GET", `/v1/publish/pages/${encodeURIComponent(artifact)}${version ? `?version=${version}` : ""}`);
  }

  /** `version` and `mark` are of the look he saw. Anything else is refused. */
  putOnline(artifact: string, version: number, mark: string): Promise<Online> {
    return this.request("POST", `/v1/publish/pages/${encodeURIComponent(artifact)}`, { version, mark });
  }

  takeDown(artifact: string): Promise<Online> {
    return this.request("DELETE", `/v1/publish/pages/${encodeURIComponent(artifact)}`);
  }

  connections(): Promise<Connection[]> {
    return this.connected("GET", "");
  }

  private async connected(method: string, path: string, body?: unknown): Promise<Connection[]> {
    return (await this.request<{ connections: Connection[] }>(method, `/v1/connections${path}`, body)).connections;
  }

  /** The hub looks at the server before it keeps anything. A program waits for a yes first. */
  addConnection(connection: NewConnection): Promise<Connection[]> {
    return this.connected("POST", "", connection);
  }

  changeConnection(id: string, change: ConnectionChange): Promise<Connection[]> {
    return this.connected("PATCH", `/${encodeURIComponent(id)}`, change);
  }

  removeConnection(id: string): Promise<Connection[]> {
    return this.connected("DELETE", `/${encodeURIComponent(id)}`);
  }

  checkConnection(id: string): Promise<Connection[]> {
    return this.connected("POST", `/${encodeURIComponent(id)}/check`);
  }

  /** `page` is the origin the app is open at. With an `id` he signs in again for that connection. */
  startSignIn(about: { id?: string; name?: string; url?: string; page: string }): Promise<SignInStart> {
    return this.request("POST", "/v1/connections/sign-in", about);
  }

  endSignIn(address: string): Promise<Connection[]> {
    return this.connected("POST", "/signed-in", { address });
  }

  askConnection(id: string): Promise<Connection[]> {
    return this.connected("POST", `/${encodeURIComponent(id)}/ask`);
  }

  /** Always allowing a tool counts only for the one in the list he saw. */
  gateTools(id: string, tools: Pick<ConnectionTool, "tool" | "print">[], gate: Gate): Promise<Connection[]> {
    const seen = Object.fromEntries(tools.map((tool) => [tool.tool, tool.print]));
    return this.connected("PUT", `/${encodeURIComponent(id)}/tools`, { tools: tools.map((tool) => tool.tool), gate, seen });
  }

  pictures(): Promise<Pictures> {
    return this.request("GET", "/v1/pictures");
  }

  changePictures(change: PicturesChange): Promise<Pictures> {
    return this.request("PUT", "/v1/pictures", change);
  }

  calls(): Promise<Calls> {
    return this.request("GET", "/v1/calls");
  }

  changeCalls(change: CallsChange): Promise<Calls> {
    return this.request("PUT", "/v1/calls", change);
  }

  /** Signs in to the phone account to see that it works, and keeps it only then. */
  signInToPhone(account: PhoneAccount): Promise<Calls> {
    return this.request("PUT", "/v1/calls/account", account, { timeoutMs: 40_000 });
  }

  signOutOfPhone(): Promise<Calls> {
    return this.request("DELETE", "/v1/calls/account");
  }

  /** Ends the call, also while it still rings. */
  async hangUpPhone(): Promise<void> {
    await this.request("POST", "/v1/calls/hang-up");
  }

  meetings(): Promise<Meetings> {
    return this.request("GET", "/v1/meetings");
  }

  changeMeetings(change: MeetingsChange): Promise<Meetings> {
    return this.request("PUT", "/v1/meetings", change);
  }

  /** Puts his seat in meetings beside his browser. How far it is comes with a `meetings` event. */
  setUpMeetings(): Promise<Meetings> {
    return this.request("POST", "/v1/meetings/setup");
  }

  /** Leaves the meeting, also while he waits to be let in. */
  async leaveMeeting(): Promise<void> {
    await this.request("POST", "/v1/meetings/leave", undefined, { timeoutMs: 40_000 });
  }

  callOffMeeting(id: string): Promise<Meetings> {
    return this.request("DELETE", `/v1/meetings/coming/${encodeURIComponent(id)}`);
  }

  /** The conversations with others that go on right now. A `dialogue` event comes with every change. */
  async liveTalks(): Promise<Talk[]> {
    return (await this.request<{ dialogues: Talk[] }>("GET", "/v1/dialogues/live")).dialogues;
  }

  talk(id: string): Promise<Talk> {
    return this.request("GET", `/v1/dialogues/${encodeURIComponent(id)}`);
  }

  /** Has Diablo say this to the other one, word for word. */
  async sayInTalk(id: string, text: string): Promise<void> {
    await this.request("POST", `/v1/dialogues/${encodeURIComponent(id)}/say`, { text });
  }

  async endTalk(id: string): Promise<void> {
    await this.request("POST", `/v1/dialogues/${encodeURIComponent(id)}/hang-up`);
  }

  async forgetTalk(id: string): Promise<void> {
    await this.request("DELETE", `/v1/dialogues/${encodeURIComponent(id)}/words`);
  }

  browser(): Promise<OwnBrowser> {
    return this.request("GET", "/v1/browser");
  }

  /** Starts setting it up on that computer and answers at once. A `browser` event comes with every step. */
  setUpBrowser(box: string): Promise<OwnBrowser> {
    return this.request("POST", "/v1/browser/setup", { box });
  }

  useBrowser(on: boolean): Promise<OwnBrowser> {
    return this.request("PUT", "/v1/browser/use", { on });
  }

  stopBrowser(): Promise<OwnBrowser> {
    return this.request("POST", "/v1/browser/stop", undefined, { timeoutMs: 40_000 });
  }

  /** Takes the page of a conversation into his hands, at the size it is shown at. `address` opens one first. */
  takeBrowser(about: { conv: string; width: number; height: number; address?: string }): Promise<BrowserView> {
    return this.request("POST", "/v1/browser/live/take", about, { timeoutMs: 60_000 });
  }

  touchBrowser(conv: string, hold: string, touch: BrowserTouch): Promise<BrowserView> {
    return this.request("POST", "/v1/browser/live/touch", { conv, hold, ...touch }, { timeoutMs: 45_000 });
  }

  async leaveBrowser(conv: string, hold: string): Promise<void> {
    await this.request("POST", "/v1/browser/live/done", { conv, hold }, { timeoutMs: 45_000 });
  }

  /** The page as a multipart stream of JPEGs, with a BrowserView in JSON whenever that changed, read with a fetch whose body streams (parts.ts). */
  browserStream(conv: string, hold: string): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/browser/live?conv=${encodeURIComponent(conv)}&hold=${encodeURIComponent(hold)}`, headers: this.headers(true) };
  }

  browserVault(): Promise<BrowserVault> {
    return this.request("GET", "/v1/browser/vault", undefined, { timeoutMs: 30_000 });
  }

  keepInBrowser(what: BrowserKeep): Promise<BrowserVault> {
    return this.request("POST", "/v1/browser/vault", what, { timeoutMs: 40_000 });
  }

  dropFromBrowser(id: string): Promise<BrowserVault> {
    return this.request("DELETE", `/v1/browser/vault/${encodeURIComponent(id)}`, undefined, { timeoutMs: 30_000 });
  }

  async browserLogins(): Promise<BrowserLogin[]> {
    return (await this.request<{ logins: BrowserLogin[] }>("GET", "/v1/browser/logins", undefined, { timeoutMs: 25_000 })).logins;
  }

  async forgetBrowserLogin(site: string): Promise<BrowserLogin[]> {
    return (await this.request<{ logins: BrowserLogin[] }>("DELETE", `/v1/browser/logins/${encodeURIComponent(site)}`, undefined, { timeoutMs: 60_000 })).logins;
  }

  skills(): Promise<SkillList> {
    return this.request("GET", "/v1/skills");
  }

  skill(name: string): Promise<WholeSkill> {
    return this.request("GET", `/v1/skills/${encodeURIComponent(name)}`);
  }

  /** Takes skills in from a link or from picked files and shows them. Nothing is kept. */
  lookAtSkills(from: { link: string } | { files: PickedFile[] }): Promise<SkillLook> {
    return this.request("POST", "/v1/skills/look", from);
  }

  /** Keeps these skills of a look just as it showed them. */
  installSkills(id: string, names: string[]): Promise<SkillList> {
    return this.request("POST", "/v1/skills/install", { id, names });
  }

  addSkill(name: string, text: SkillText): Promise<SkillList> {
    return this.request("POST", "/v1/skills", { name, ...text });
  }

  /** 409 when it was changed since `stamp`. */
  editSkill(name: string, text: SkillText, stamp: string): Promise<SkillList> {
    return this.request("PUT", `/v1/skills/${encodeURIComponent(name)}`, { ...text, stamp });
  }

  switchSkill(name: string, on: boolean): Promise<SkillList> {
    return this.request("PATCH", `/v1/skills/${encodeURIComponent(name)}`, { on });
  }

  /** Forgetting keeps it, so restoreSkill brings it back. */
  forgetSkill(name: string): Promise<SkillList> {
    return this.request("DELETE", `/v1/skills/${encodeURIComponent(name)}`);
  }

  restoreSkill(name: string): Promise<SkillList> {
    return this.request("POST", `/v1/skills/${encodeURIComponent(name)}/restore`);
  }

  async cancelQuestion(id: string): Promise<void> {
    await this.request("POST", "/v1/questions/cancel", { id });
  }

  async uploadFile(file: Blob, name: string, stop?: AbortSignal): Promise<UploadedFile> {
    const controller = new AbortController();
    const end = () => controller.abort();
    if (stop?.aborted) end();
    stop?.addEventListener("abort", end);
    const timer = setTimeout(() => controller.abort(), 60_000);
    try {
      const response = await this.fetchFn(`${this.base}/v1/files?name=${encodeURIComponent(name)}`, {
        method: "POST",
        headers: {
          ...this.headers(true, false),
          "Content-Type": file.type || "application/octet-stream",
        },
        body: file,
        signal: controller.signal,
      });
      const text = await response.text();
      if (!response.ok) {
        let detail = `${response.status}`;
        try {
          detail = JSON.parse(text).detail || detail;
        } catch {
        }
        throw new HubError(response.status, detail);
      }
      return JSON.parse(text) as UploadedFile;
    } finally {
      clearTimeout(timer);
      stop?.removeEventListener("abort", end);
    }
  }

  async fileBytes(id: string): Promise<Blob> {
    const { uri, headers } = this.file(id);
    const response = await this.fetchFn(uri, { headers });
    if (!response.ok) throw new HubError(response.status, `the hub answered ${response.status}`);
    return response.blob();
  }

  async transcribeAudio(blob: Blob, filename = "clip.webm"): Promise<{ text: string; language?: string; backend?: string }> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 60_000);
    try {
      const response = await this.fetchFn(`${this.base}/v1/stt`, {
        method: "POST",
        headers: {
          ...this.headers(true, false),
          "Content-Type": blob.type || "audio/webm",
          "X-Filename": filename,
        },
        body: blob,
        signal: controller.signal,
      });
      const text = await response.text();
      if (!response.ok) {
        let detail = `${response.status}`;
        try {
          detail = JSON.parse(text).detail || detail;
        } catch {
        }
        throw new HubError(response.status, detail);
      }
      return JSON.parse(text) as { text: string; language?: string; backend?: string };
    } finally {
      clearTimeout(timer);
    }
  }

  /** A piece of a reply as audio, in the voice of the persona who gave it. */
  async speech(text: string, extra: { message?: number; persona?: string } = {}): Promise<Blob> {
    const response = await this.fetchFn(`${this.base}/v1/speech`, {
      method: "POST",
      headers: this.headers(true, true),
      body: JSON.stringify({ text, ...extra }),
    });
    if (!response.ok) {
      const detail = await response.json().then((x: { detail?: unknown }) => x.detail, () => null);
      throw new HubError(response.status, typeof detail === "string" ? detail : `${response.status}`);
    }
    return response.blob();
  }

  /** One hub setting, like `speaking_mode`, or null when it was never set. */
  async setting(key: string): Promise<string | null> {
    const out = await this.request<{ value?: string | null }>("GET", `/v1/settings/${encodeURIComponent(key)}`);
    return out.value ?? null;
  }

  async putSetting(key: string, value: string): Promise<void> {
    await this.request("PUT", `/v1/settings/${encodeURIComponent(key)}`, { value });
  }

  group(): Promise<GroupRoom> {
    return this.request("GET", "/v1/group");
  }

  /** One line of his in the group room. The answers come one by one, each with a `group` event. */
  sayInGroup(text: string, source: string, clientId: string): Promise<GroupRoom> {
    return this.request("POST", "/v1/group/lines", { text, source, client_id: clientId }, { timeoutMs: 45_000 });
  }

  stopGroup(): Promise<GroupRoom> {
    return this.request("POST", "/v1/group/stop", undefined, { timeoutMs: 30_000 });
  }

  clearGroup(): Promise<GroupRoom> {
    return this.request("DELETE", "/v1/group/lines", undefined, { timeoutMs: 30_000 });
  }

  addToGroup(name: string, brief = ""): Promise<GroupRoom> {
    return this.request("POST", "/v1/group/members", { name, brief });
  }

  removeFromGroup(id: string): Promise<GroupRoom> {
    return this.request("DELETE", `/v1/group/members/${encodeURIComponent(id)}`);
  }

  /** The chat turns running now, with what each typed reply says so far. */
  async turns(): Promise<LiveTurn[]> {
    return (await this.request<{ turns: LiveTurn[] }>("GET", "/v1/turns")).turns;
  }

  /** The lines of a section that wait their turn, in order. */
  async queue(section: string): Promise<QueuedLine[]> {
    return (await this.request<{ lines: QueuedLine[] }>("GET", `/v1/queue?section=${encodeURIComponent(section)}`)).lines;
  }

  /** Hands a typed line over: it runs when nothing else does, or with `now` at once, and what runs is
   * stopped. The same client id again is the same line. Null when it was answered already. */
  async sendQueued(
    section: string,
    text: string,
    clientId: string,
    source: string,
    extra: { edits?: number; reply_to?: number; attachments?: string[]; now?: boolean } = {},
  ): Promise<QueuedLine | null> {
    const body = { text, section, source, client_id: clientId, ...extra };
    return (await this.request<{ line: QueuedLine | null }>("POST", "/v1/queue", body)).line;
  }

  /** Changes a line that has not started: its words, a hold while he edits it, or its place (before a
   * line, or last for null). With now it goes next and what runs is stopped. 409 once he is at it. */
  async changeQueued(clientId: string, change: { text?: string; attachments?: string[]; held?: boolean; before?: string | null; now?: boolean }): Promise<void> {
    await this.request("PUT", `/v1/queue/${encodeURIComponent(clientId)}`, change);
  }

  async dropQueued(clientId: string): Promise<void> {
    await this.request("DELETE", `/v1/queue/${encodeURIComponent(clientId)}`);
  }

  /** Puts a waiting line first and stops what runs before it. */
  async sendQueuedNow(clientId: string): Promise<void> {
    await this.request("POST", `/v1/queue/${encodeURIComponent(clientId)}/now`);
  }

  /** Adds a waiting line to the reply he is writing now. */
  async joinQueued(clientId: string): Promise<void> {
    await this.request("POST", `/v1/queue/${encodeURIComponent(clientId)}/join`);
  }

  async stopTurn(section: string): Promise<boolean> {
    const out = await this.request<{ stopped: boolean }>("POST", "/v1/turns/stop", { section });
    return out.stopped;
  }

  async answerQuestion(id: string, answer: { choices?: number[]; text?: string }): Promise<void> {
    await this.request("POST", `/v1/questions/${encodeURIComponent(id)}/answer`, answer);
  }

  /**
   * Answers a question and waits for the turn it starts, like chat: the hub stores his pick as
   * a message and runs Diablo's reply before it answers.
   */
  async answerAndWait(
    id: string,
    answer: { choices?: number[]; text?: string },
    clientId: string,
    source: string,
  ): Promise<{ reply: string; id: number }> {
    const out = await this.request<{ reply?: string; id?: number }>(
      "POST",
      `/v1/questions/${encodeURIComponent(id)}/answer`,
      { ...answer, source, client_id: clientId },
      { timeoutMs: 10 * 60_000 },
    );
    return { reply: out.reply ?? "", id: out.id ?? 0 };
  }

  /**
   * Where a stored file lives. The hub wants the token as a header here, so React Native passes
   * `headers` to its Image source and the web fetches it into a blob URL.
   */
  file(fileId: string): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/files/${encodeURIComponent(fileId)}`, headers: this.headers(true) };
  }

  /** What the room camera is doing. */
  camera(): Promise<CameraStatus> {
    return this.request("GET", "/v1/camera");
  }

  /**
   * The live picture: a multipart stream of JPEGs, each with what the detector saw riding in its
   * X-Vision header (docs/camera.md). Read with a fetch whose body streams.
   */
  cameraStream(): { uri: string; headers: Record<string, string> } {
    return { uri: `${this.base}/v1/camera/stream`, headers: this.headers(true) };
  }

  /**
   * Holds the event stream open until signal aborts or the hub closes it. Resolves when it
   * ends, rejects on an HTTP error. The caller reconnects. `text` asks for typed replies word
   * by word too (turn_text), and `onBytes` hears that the hub answered and every piece it sends, keepalives included.
   */
  async events(
    onEvent: (event: HubEvent) => void,
    opts: { ping?: number; text?: boolean; signal?: AbortSignal; onBytes?: () => void } = {},
  ): Promise<void> {
    const q = new URLSearchParams();
    if (opts.ping) q.set("ping", String(opts.ping));
    if (opts.text) q.set("text", "1");
    const query = q.toString();
    const response = await this.fetchFn(`${this.base}/v1/events${query ? `?${query}` : ""}`, {
      headers: this.headers(true),
      signal: opts.signal,
    });
    if (!response.ok) throw new HubError(response.status, `events ${response.status}`);
    opts.onBytes?.();
    const feed = sseParser(onEvent);
    const body = response.body;
    if (!body) {
      feed(await response.text());
      return;
    }
    const reader = body.getReader();
    const decoder = new TextDecoder();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      opts.onBytes?.();
      feed(decoder.decode(value, { stream: true }));
    }
  }

  private headers(auth: boolean, json = false): Record<string, string> {
    const h: Record<string, string> = {};
    if (json) h["Content-Type"] = "application/json";
    if (auth && this.token) h[TOKEN_HEADER] = this.token;
    return h;
  }

  private async request<T>(
    method: string,
    path: string,
    body?: unknown,
    opts: { auth?: boolean; timeoutMs?: number } = {},
  ): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), opts.timeoutMs ?? this.timeoutMs);
    let response: Response;
    try {
      response = await this.fetchFn(`${this.base}${path}`, {
        method,
        headers: this.headers(opts.auth !== false, body !== undefined),
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (e) {
      throw new HubError(0, controller.signal.aborted ? "the hub did not answer in time" : `cannot reach the hub: ${String(e)}`);
    } finally {
      clearTimeout(timer);
    }
    const text = await response.text();
    if (!response.ok) {
      let detail: string | undefined;
      try {
        detail = JSON.parse(text).detail;
      } catch {
        // not JSON
      }
      throw new HubError(response.status, typeof detail === "string" ? detail : `the hub answered ${response.status}`);
    }
    return (text ? JSON.parse(text) : {}) as T;
  }
}

/**
 * Picks the first hub in `bases` that answers health, in order: the Pi, then the standby.
 * The standby answers only while the Pi is down, so this moves between them on its own.
 */
export async function pickHub(bases: string[], token: string | null, options: Options = {}): Promise<Hub | null> {
  for (const base of bases) {
    const hub = new Hub(base, token, options);
    try {
      await hub.ping();
      return hub;
    } catch {
      // try the next
    }
  }
  return null;
}
