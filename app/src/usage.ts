import { clock } from "./days";
import { S } from "./strings";
import { color, overuse as overTones, service as tints } from "./tokens";

export type CostState = "exact" | "at least" | "unknown" | "plan" | "credits";
export type Metric = "cost" | "tokens" | "limits";
export type Counted = "cost" | "tokens";
export const METRICS: Metric[] = ["cost", "tokens", "limits"];
export const SPANS = [1, 7, 30, 90] as const;

export type Limit = { label: string; left: number; amount: number | null; unit: string; resets: number | null; even: number | null; overuse: number; derived: boolean; state: "ok" | "near" | "out" };
export type Model = { name: string | null; calls: number; tokens: number; cost: number | null; state: CostState };
export type Figure = { live: boolean; left: number | null; unit: string; since: number | null; set: boolean; editable: boolean };
export type Setup = { code: string; message: string; steps: string[]; link: { label: string; url: string } | null };
export type Service = {
  active: boolean;
  figure: Figure | null;
  setup: Setup | null;
  id: string;
  name: string;
  status: string;
  error: string;
  checked: number | null;
  counts: boolean;
  cost: number | null;
  state: CostState;
  plan: number | null;
  tokens: number;
  calls: number;
  word: string;
  limits: Limit[];
  balance: { amount: number; unit: string } | null;
  models: Model[];
  unplaced: number;
};
export type Total = { cost: number | null; state: CostState; plan: number | null; planUnknown: boolean; tokens: number; calls: number };
export type Point = { at: number; cost: Record<string, number>; tokens: Record<string, number>; unpriced: string[] };
export type Chart = { step: "hour" | "day"; start: number; end: number; points: Point[]; unplaced: number };
export type Usage = { at: number; days: number; total: Total; services: Service[]; chart: Chart };

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : {});
const arr = (v: unknown): Raw[] => (Array.isArray(v) ? v.map(obj) : []);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const maybe = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const num = (v: unknown) => maybe(v) ?? 0;
const STATES: CostState[] = ["exact", "at least", "unknown", "plan", "credits"];
const stateOf = (v: unknown): CostState => (STATES.includes(v as CostState) ? (v as CostState) : "unknown");
const sums = (v: unknown): Record<string, number> => Object.fromEntries(Object.entries(obj(v)).filter((e): e is [string, number] => typeof e[1] === "number" && e[1] > 0));

function figureOf(v: unknown): Figure | null {
  if (!v) return null;
  const f = obj(v);
  return { live: f.live === true, left: maybe(f.left), unit: str(f.unit), since: maybe(f.since), set: f.set === true, editable: f.editable === true };
}

function setupOf(v: unknown): Setup | null {
  const p = obj(v);
  if (!str(p.message)) return null;
  const link = obj(p.link);
  return {
    code: str(p.code),
    message: str(p.message),
    steps: Array.isArray(p.steps) ? p.steps.filter((s): s is string => typeof s === "string") : [],
    link: str(link.url).startsWith("https://") ? { label: str(link.label), url: str(link.url) } : null,
  };
}

export function parseLeft(text: string): number | null {
  const t = text.trim();
  const plain = /^\d{1,3}([ ,.]\d{3})+$/.test(t) ? t.replace(/[ ,.]/g, "") : t.replace(",", ".");
  return /^\d+(\.\d+)?$/.test(plain) ? Number(plain) : null;
}

export function readUsage(body: unknown): Usage | null {
  const x = obj(body);
  if (!Array.isArray(x.services) || !x.total || !x.chart) return null;
  const t = obj(x.total);
  const c = obj(x.chart);
  const services = arr(x.services)
    .map((s) => ({ s, v: obj(s.shown) }))
    .filter(({ v }) => v.active === true || setupOf(v.setup) !== null)
    .map(({ s, v }): Service => {
      const b = obj(v.balance);
      return {
        active: v.active === true,
        figure: figureOf(v.figure),
        setup: setupOf(v.setup),
        id: str(s.id),
        name: str(s.name) || str(s.id),
        status: str(s.status),
        error: str(s.error),
        checked: maybe(s.checked),
        counts: v.counts === true,
        cost: maybe(v.cost),
        state: stateOf(v.cost_state),
        plan: maybe(v.plan_month),
        tokens: num(v.tokens),
        calls: num(v.calls),
        word: str(v.call_word) || "call",
        limits: arr(v.limits).map((l) => ({
          label: str(l.label),
          left: Math.max(0, Math.min(1, num(l.left))),
          amount: maybe(l.amount),
          unit: str(l.unit),
          resets: maybe(l.resets_at),
          even: maybe(l.even),
          overuse: Math.max(0, num(l.overuse)),
          derived: l.derived === true,
          state: l.state === "near" || l.state === "out" ? l.state : "ok",
        })),
        balance: maybe(b.amount) === null ? null : { amount: num(b.amount), unit: str(b.unit) },
        models: arr(v.models).map((m) => ({ name: typeof m.model === "string" ? m.model : null, calls: num(m.calls), tokens: num(m.tokens), cost: maybe(m.cost), state: stateOf(m.cost_state) })),
        unplaced: num(v.unplaced),
      };
    });
  return {
    at: num(x.generated),
    days: num(x.days),
    total: { cost: maybe(t.cost), state: stateOf(t.cost_state), plan: maybe(t.plan_month), planUnknown: t.plan_unknown === true, tokens: num(t.tokens), calls: num(t.calls) },
    services,
    chart: {
      step: c.step === "hour" ? "hour" : "day",
      start: num(c.start),
      end: num(c.end),
      points: arr(c.points).map((p) => ({ at: num(p.at), cost: sums(p.cost), tokens: sums(p.tokens), unpriced: Array.isArray(p.unpriced) ? p.unpriced.filter((i): i is string => typeof i === "string") : [] })),
      unplaced: num(c.unplaced),
    },
  };
}

export const stillToday = (u: Usage | null, now: number) => (u && now < u.chart.end * 1000 ? u : null);

/** Whether it may stand under the name of its span: one day is only Today until midnight. */
export const underSpan = (u: Usage, now: number) => u.days !== 1 || stillToday(u, now) !== null;

function grouped(n: number, digits = 0): string {
  const [whole, rest] = n.toFixed(digits).split(".");
  const commas = whole.replace(/\B(?=(\d{3})+$)/g, ",");
  return rest ? `${commas}.${rest}` : commas;
}

export function money(value: number): string {
  if (value > 0 && value < 0.01) return `$${value.toFixed(Math.min(8, 1 - Math.floor(Math.log10(value))))}`;
  return `$${grouped(value, value >= 1000 ? 0 : 2)}`;
}

export function compact(value: number): string {
  const step = ([[1e9, "B"], [1e6, "M"], [1e3, "k"]] as const).find(([size]) => value >= size * 0.9995);
  if (!step) return String(Math.round(value));
  const short = value / step[0];
  return `${short >= 100 ? Math.round(short) : Number(short.toFixed(1))}${step[1]}`;
}

export function amountIn(value: number, unit: string): string {
  return unit === "usd" ? money(value) : S.usage.unit(compact(value), unit);
}

export function costText(cost: number | null, state: CostState): string {
  if (state === "credits") return S.usage.credits;
  if (cost === null) return S.usage.unknown;
  return state === "at least" ? S.usage.atLeast(money(cost)) : money(cost);
}

export function planText(plan: number | null): string {
  return plan ? S.usage.monthly(`$${Number.isInteger(plan) ? grouped(plan) : plan.toFixed(2)}`) : S.usage.flat;
}

export function serviceText(s: Service, metric: Counted): string {
  if (metric === "tokens") return s.tokens ? compact(s.tokens) : S.usage.none;
  return s.state === "plan" ? planText(s.plan) : costText(s.cost, s.state);
}

export const calls = (n: number, word: string) => S.usage.calls(compact(n), word, n === 1);

export function ranked(list: Service[], metric: Counted): Service[] {
  const weight = (s: Service) => (metric === "tokens" ? s.tokens : s.state === "plan" ? Infinity : (s.cost ?? -1));
  return list.filter((s) => s.active).sort((a, b) => (weight(b) === weight(a) ? b.calls - a.calls : weight(b) - weight(a)));
}

export type ModelRow = Model & { service: Service };
export function modelRows(list: Service[], metric: Counted): ModelRow[] {
  return list
    .filter((s) => s.active && (metric === "tokens" || s.counts))
    .flatMap((s) => s.models.map((m) => ({ ...m, service: s })))
    .filter((m) => metric === "cost" || m.tokens > 0)
    .sort((a, b) => (metric === "tokens" ? b.tokens - a.tokens : (b.cost ?? -1) - (a.cost ?? -1)) || b.calls - a.calls);
}

export type Part = { service: Service; value: number; unpriced: boolean };
export type Slot = { at: number; name: string; parts: Part[]; total: number; state: CostState };

const NOON = 12 * 3600;
const day = (at: number) => new Date((at + NOON) * 1000);
const weekday = (at: number) => S.days.weekday[day(at).getDay()].slice(0, 3);
const date = (at: number) => `${day(at).getDate()} ${S.days.month[day(at).getMonth()].slice(0, 3)}`;

function slotName(c: Chart, i: number): string {
  const at = c.points[i].at;
  const last = i === c.points.length - 1;
  if (c.step === "hour") return S.usage.hour(clock(at), last ? S.usage.now : clock(at + 3600));
  return last ? S.days.today : `${weekday(at)} ${date(at)}`;
}

export function slots(c: Chart, shown: Service[], metric: Counted): Slot[] {
  return c.points.map((p, i) => {
    const parts = shown
      .map((service) => ({ service, value: p[metric][service.id] ?? 0, unpriced: metric === "cost" && p.unpriced.includes(service.id) }))
      .filter((x) => x.value > 0 || x.unpriced)
      .sort((a, b) => b.value - a.value);
    const total = parts.reduce((sum, x) => sum + x.value, 0);
    const short = parts.some((x) => x.unpriced);
    return { at: p.at, name: slotName(c, i), parts, total, state: !short ? "exact" : total > 0 ? "at least" : "unknown" };
  });
}

export const slotText = (value: number, unpriced: boolean, metric: Counted) => (metric === "tokens" ? compact(value) : costText(unpriced && !value ? null : value, unpriced ? "at least" : "exact"));

export type Scale = { low: number; high: number; marks: { text: string; at: number }[] };
const FLOOR_GAP = 0.4;

export const heightOn = (value: number, s: Pick<Scale, "low" | "high">) => (value > 0 ? Math.max(0.15, Math.log10(value) - s.low + FLOOR_GAP) / (s.high - s.low + FLOOR_GAP) : 0);

function markText(power: number, metric: Counted): string {
  const value = 10 ** power;
  return metric === "tokens" ? compact(value) : power < 0 ? `$${value.toFixed(Math.max(2, -power))}` : `$${compact(value)}`;
}

export function logScale(list: Slot[], metric: Counted, room = 7): Scale | null {
  const values = list.flatMap((x) => x.parts.map((p) => p.value)).filter((v) => v > 0);
  if (!values.length) return null;
  const least = Math.floor(Math.log10(Math.min(...values)) + 1e-9);
  const low = metric === "cost" ? Math.max(-3, Math.min(-2, least)) : least;
  const high = Math.max(low + 1, Math.ceil(Math.log10(Math.max(...values)) - 1e-9));
  const every = Math.ceil((high - low + 1) / room);
  const marks: Scale["marks"] = [];
  for (let p = high; p >= low; p -= every) marks.push({ text: markText(p, metric), at: heightOn(10 ** p, { low, high }) });
  return { low, high, marks };
}

export function across(c: Chart, i: number): number {
  if (c.step === "hour") return c.end > c.start ? (c.points[i].at + 1800 - c.start) / (c.end - c.start) : 0;
  return c.points.length > 1 ? i / (c.points.length - 1) : 0.5;
}

export function ticks(c: Chart, room: number): { text: string; at: number }[] {
  if (c.step === "hour") {
    const length = c.end - c.start;
    const named = (h: number) => (h === 24 && clock(c.start) === "00:00" ? "24:00" : clock(c.start + h * 3600));
    return (room >= 5 ? [0, 6, 12, 18, 24] : [0, 12, 24]).map((h) => ({ text: named(h), at: length > 0 ? Math.min(1, (h * 3600) / length) : 0 }));
  }
  const n = c.points.length;
  const every = Math.max(1, Math.ceil(n / Math.max(1, room)));
  return c.points
    .map((p, i) => ({ text: n <= 7 ? weekday(p.at) : date(p.at), at: across(c, i), keep: (n - 1 - i) % every === 0 }))
    .filter((t) => t.keep)
    .map(({ text, at }) => ({ text, at }));
}

export function runs(values: number[]): [number, number][] {
  const out: [number, number][] = [];
  values.forEach((value, i) => {
    if (!(value > 0)) return;
    const last = out[out.length - 1];
    if (last && last[1] === i - 1) last[1] = i;
    else out.push([i, i]);
  });
  return out;
}

export function pace(l: Limit): "fast" | "slow" | null {
  if (l.even === null || l.state === "out" || l.left <= 0) return null;
  return l.left < l.even - 0.05 ? "fast" : l.left > l.even + 0.05 ? "slow" : null;
}

/** True for a service that refuses calls while every limit listed for it has room, as when a window the page leaves out is used up. */
export const stopped = (s: Service) => s.status === "out" && !s.limits.some((l) => l.state === "out");

/** The limit closest to its end. A derived one is left out: Claude goes on answering when a day's share is gone. */
export function tightest(u: Usage): { service: Service; limit: Limit } | null {
  const all = u.services.flatMap((service) => service.limits.filter((l) => !l.derived && (l.resets !== null || l.state !== "ok")).map((limit) => ({ service, limit })));
  return all.sort((a, b) => a.limit.left - b.limit.left)[0] ?? null;
}

export const tintOf = (id: string) => tints[id] ?? color.sub;

/** What a limit's bar wears: its service's own colour as the fill, and an outline in attention's colour once it is nearly or fully used, so the warning never rests on the fill alone. */
export function meterLook(id: string, state: Limit["state"]): { fill: string; edge: string | null; tick: string; tickEdge: string } {
  return { fill: tintOf(id), edge: state === "ok" ? null : color.attention, tick: color.text, tickEdge: color.bg };
}

const overTone = (level: number) => overTones[Math.max(1, Math.min(overTones.length, level)) - 1];

/** How a day's share that is overrun is drawn, as banditshell's PaceBar does it: the day being eaten into fills red from the right, over the tone of the full days before it, a step darker for each. */
export function overLook(overuse: number): { text: string; ink: string; share: number; fill: string; track: string | null } | null {
  if (!(overuse > 0)) return null;
  const full = Math.ceil(overuse) - 1;
  const percent = Math.round(overuse * 100);
  return { text: percent ? `-${percent}%` : "0%", ink: overTone(1), share: overuse - full, fill: overTone(full + 1), track: full ? overTone(full) : null };
}
