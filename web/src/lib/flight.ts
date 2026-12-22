const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const STATUS_WORDS: Record<FlightStatus, string> = { on_time: "On time", changed: "Changed", delayed: "Delayed", cancelled: "Cancelled" };

export type FlightStatus = "on_time" | "changed" | "delayed" | "cancelled";
export type Tone = "fail" | "warn" | "ok" | "info";

export type Airport = { code: string; city: string; terminal: string; gate: string };
export type Leg = {
  flight: string;
  airline: string;
  date: string;
  from: Airport;
  to: Airport;
  depart: string;
  arrive: string;
  departTz: string;
  arriveTz: string;
  /** Days between departure and arrival, from the two dates: 1 for a flight that lands tomorrow, -1 across the date line westwards. */
  later: number;
  duration: string;
  seat: string;
  status: FlightStatus | "";
  wasDepart: string;
  wasArrive: string;
};
export type Option = { label: string; url: string; say: string };
export type Notice = { title: string; text: string; tone: Tone; deadline: string; options: Option[] };
export type Flight = { title: string; airline: string; booking: string; passengers: string[]; status: FlightStatus | ""; legs: Leg[]; notices: Notice[] };

type R = Record<string, unknown>;
const str = (v: unknown) => (typeof v === "string" ? v.trim() : typeof v === "number" ? String(v) : "");
const rec = (v: unknown): R => (v && typeof v === "object" && !Array.isArray(v) ? (v as R) : {});
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

const STATUSES: FlightStatus[] = ["cancelled", "delayed", "changed", "on_time"];
const status = (v: unknown): FlightStatus | "" => (STATUSES as string[]).includes(str(v)) ? (str(v) as FlightStatus) : "";

function airport(v: unknown): Airport {
  const a = typeof v === "string" ? { code: v } : rec(v);
  return { code: str(a.code).toUpperCase(), city: str(a.city), terminal: str(a.terminal), gate: str(a.gate) };
}

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

/** A YYYY-MM-DD date as a day number, or null when it is written some other way. */
function day(text: string): number | null {
  const m = ISO.exec(text);
  return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) / 86400000 : null;
}

/** A YYYY-MM-DD date the way the card prints it, like Sat 12 Dec; any other text as it came. */
export function shortDate(text: string): string {
  const n = day(text);
  if (n == null) return text;
  const d = new Date(n * 86400000);
  return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

function leg(v: unknown): Leg {
  const l = rec(v);
  const date = str(l.date);
  const from = day(date);
  const to = day(str(l.arrive_date));
  return {
    flight: str(l.flight).toUpperCase(),
    airline: str(l.airline),
    date,
    from: airport(l.from),
    to: airport(l.to),
    depart: str(l.depart),
    arrive: str(l.arrive),
    departTz: str(l.depart_tz),
    arriveTz: str(l.arrive_tz),
    later: from != null && to != null ? to - from : 0,
    duration: str(l.duration),
    seat: str(l.seat),
    status: status(l.status),
    wasDepart: str(l.was_depart),
    wasArrive: str(l.was_arrive),
  };
}

function notice(v: unknown): Notice | null {
  const n = rec(v);
  const title = str(n.title);
  const text = str(n.text);
  if (!title && !text) return null;
  const tone = ["fail", "warn", "info"].includes(str(n.tone)) ? (str(n.tone) as Tone) : "warn";
  const options = list(n.options)
    .map(rec)
    .map((o) => ({ label: str(o.label), url: /^https:\/\//.test(str(o.url)) ? str(o.url) : "", say: str(o.say) }))
    .filter((o) => o.label);
  return { title, text, tone, deadline: str(n.deadline), options };
}

/** The worst of several statuses: cancelled over delayed over changed over on time. */
export const worst = (all: (FlightStatus | "")[]): FlightStatus | "" => STATUSES.find((s) => all.includes(s)) ?? "";

/** A flight block from the hub as the card draws it. Legs without both airport codes are left out. */
export function parseFlight(b: R): Flight {
  const legs = list(b.legs).map(leg).filter((l) => l.from.code && l.to.code);
  return {
    title: str(b.title),
    airline: str(b.airline),
    booking: str(b.booking).toUpperCase(),
    passengers: list(b.passengers).map(str).filter(Boolean),
    status: worst([status(b.status), ...legs.map((l) => l.status)]),
    legs,
    notices: list(b.notices).map(notice).filter((n): n is Notice => n !== null),
  };
}

/** How loud a status is drawn: cancelled fails, changed and delayed warn, on time is fine. */
export const toneOf = (s: FlightStatus | ""): Tone => (s === "cancelled" ? "fail" : s === "changed" || s === "delayed" ? "warn" : s === "on_time" ? "ok" : "info");
