import type { Schedule, ScheduleChange, ScheduleIdea, ScheduleKind, NewSchedule } from "@diablo/hub";
import { WORDS } from "./words";

export const CADENCES = ["none", "hourly", "daily", "weekdays", "weekly", "every", "cron", "manual"] as const;
export type Cadence = (typeof CADENCES)[number];
export type Unit = "m" | "h" | "d";

/** What the form holds. The times are wall time in the hub's zone. */
export type Draft = {
  kind: ScheduleKind;
  text: string;
  name: string;
  cadence: Cadence;
  date: string;
  time: string;
  every: string;
  unit: Unit;
  cron: string;
  model: string;
  effort: string;
  lands: "room" | "history";
  notify: boolean;
};

export type Wall = { date: string; time: string };

const pad = (n: number) => String(n).padStart(2, "0");

/** The wall clock in a zone. */
export function wallNow(zone: string, now = new Date()): Wall {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(now).map((p) => [p.type, p.value]),
  );
  return { date: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` };
}

/** Calendar days after a date, whatever the clocks do in between. */
export function addDays(date: string, days: number): string {
  const [y = 1970, m = 1, d = 1] = date.split("-").map(Number);
  const at = new Date(Date.UTC(y, m - 1, d + days));
  return `${at.getUTCFullYear()}-${pad(at.getUTCMonth() + 1)}-${pad(at.getUTCDate())}`;
}

/** 0 for Monday to 6 for Sunday. */
export function weekday(date: string): number {
  return (new Date(`${date}T00:00:00Z`).getUTCDay() + 6) % 7;
}

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** The first such day whose time is still to come. */
export function nextOn(day: number, time: string, now: Wall): string {
  const ahead = (day - weekday(now.date) + 7) % 7;
  return addDays(now.date, ahead === 0 && time <= now.time ? 7 : ahead);
}

/** Today while that time is still to come, else tomorrow. */
export function soonest(time: string, now: Wall): string {
  return time > now.time ? now.date : addDays(now.date, 1);
}

/** The form after he picks another cadence. day is the weekday he last chose, kept while the date goes elsewhere. */
export function recast(d: Draft, cadence: Cadence, day: number, now: Wall): Draft {
  let date = d.date || now.date;
  if (cadence === "weekly") date = weekday(date) === day ? date : nextOn(day, d.time, now);
  else if ((cadence === "none" || cadence === "every") && `${date}T${d.time}` <= `${now.date}T${now.time}`) date = soonest(d.time, now);
  return { ...d, cadence, date };
}

export function emptyDraft(now: Wall): Draft {
  return {
    kind: "task", text: "", name: "", cadence: "daily", date: addDays(now.date, 1), time: "09:00", every: "3", unit: "h", cron: "0 9 * * 1-5",
    model: "", effort: "", lands: "room", notify: false,
  };
}

function cadenceOf(recurrence: string): Partial<Draft> {
  const every = /^every (\d+)([mhd])$/.exec(recurrence);
  if (every) return { cadence: "every", every: every[1] ?? "3", unit: every[2] as Unit };
  if (recurrence.startsWith("cron ")) return { cadence: "cron", cron: recurrence.slice(5) };
  return { cadence: (CADENCES as readonly string[]).includes(recurrence) ? (recurrence as Cadence) : "none" };
}

export function draftOf(row: Schedule, now: Wall): Draft {
  const [date = now.date, time = "09:00"] = (row.time || `${now.date}T09:00`).split("T");
  return {
    ...emptyDraft(now), kind: row.kind, text: row.text, name: row.name, date, time, model: row.model, effort: row.effort,
    lands: row.lands, notify: row.notify, ...cadenceOf(row.recurrence),
  };
}

export function draftOfIdea(idea: ScheduleIdea, now: Wall): Draft {
  const [date, time] = idea.due.includes("T") ? idea.due.split("T") : [addDays(now.date, 1), idea.due];
  return { ...emptyDraft(now), kind: idea.kind, name: idea.title, text: idea.text, date: date ?? now.date, time: time ?? "09:00", ...cadenceOf(idea.repeat) };
}

export function repeatOf(d: Draft): string {
  if (d.cadence === "every") return `every ${Number(d.every) || 0}${d.unit}`;
  if (d.cadence === "cron") return `cron ${d.cron.trim()}`;
  return d.cadence;
}

/** The time as the hub takes it: with its date where the date matters, a clock time alone where it does not. */
export function dueOf(d: Draft): string {
  if (d.cadence === "cron" || d.cadence === "manual") return "";
  if (d.cadence === "none" || d.cadence === "weekly" || d.cadence === "every") return d.date && d.time ? `${d.date}T${d.time}` : "";
  return d.time;
}

/** Whether there is enough in it to ask the hub about. */
export function timed(d: Draft): boolean {
  if (d.cadence === "manual") return true;
  if (d.cadence === "cron") return d.cron.trim() !== "";
  return dueOf(d) !== "" && (d.cadence !== "every" || Number(d.every) > 0);
}

const OPTIONS = ["name", "model", "effort", "lands", "notify"] as const;

export function newOf(d: Draft): NewSchedule {
  const { name, model, effort, lands, notify } = d;
  return { kind: d.kind === "message" ? "message" : "task", text: d.text.trim(), due: dueOf(d), repeat: repeatOf(d), name: name.trim(), model, effort, lands, notify };
}

/** Only what he changed, so an edit of the words never moves the time. */
export function changeOf(before: Draft, after: Draft): ScheduleChange {
  const change: ScheduleChange = {};
  if (after.text.trim() !== before.text.trim()) change.text = after.text.trim();
  const moved = dueOf(after) !== dueOf(before);
  const recast = repeatOf(after) !== repeatOf(before);
  if (recast) change.repeat = repeatOf(after);
  if ((moved || recast) && dueOf(after)) change.due = dueOf(after);
  for (const name of OPTIONS) if (after[name] !== before[name]) Object.assign(change, { [name]: after[name] });
  return change;
}

function dayWords(date: string, today: string): string {
  if (date === today) return "Today";
  if (date === addDays(today, 1)) return "Tomorrow";
  if (date === addDays(today, -1)) return "Yesterday";
  const at = new Date(`${date}T00:00:00Z`);
  const year = date.slice(0, 4) === today.slice(0, 4) ? {} : { year: "numeric" as const };
  return at.toLocaleDateString("en-GB", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short", ...year }).replace(",", "");
}

/** "Tomorrow at 09:00" for an instant, in the hub's zone. */
export function whenWords(at: Date, zone: string, now = new Date()): string {
  const wall = wallNow(zone, at);
  return `${dayWords(wall.date, wallNow(zone, now).date)} at ${wall.time}`;
}

/** One line of an answer without its Markdown marks. */
export function plainLine(text: string): string {
  return text
    .replace(/\[([^\]]+)\]\([^)\s]*\)/g, "$1")
    .replace(/(^|\s)(#{1,6}|>)\s+/g, "$1")
    .replace(/\*\*|__|`+/g, "")
    .trim();
}

/** "Every weekday at 08:00", as the hub words the cadence; "Once" for one that comes a single time. */
export function repeatsWords(row: Pick<Schedule, "recurrence" | "repeats">): string {
  if (row.recurrence === "none") return WORDS.repeats.none;
  if (row.recurrence === "manual") return WORDS.repeats.manual;
  return row.repeats.charAt(0).toUpperCase() + row.repeats.slice(1);
}
