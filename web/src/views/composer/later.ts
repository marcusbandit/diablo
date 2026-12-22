import { addDays, nextOn, wallNow, whenWords, type Wall } from "../schedules/when";
import { WORDS } from "../schedules/words";

export type Later = { label: string; due: string };

/** The ready times to send at, in the hub's wall time: only those still to come, and no time twice. */
export function laterTimes(now: Wall): Later[] {
  const tomorrow = addDays(now.date, 1);
  const monday = nextOn(0, "09:00", now);
  return [
    { label: WORDS.later.hour, due: "+60m" },
    ...(now.time < "08:30" ? [{ label: WORDS.later.today, due: `${now.date}T09:00` }] : []),
    ...(now.time < "17:30" ? [{ label: WORDS.later.evening, due: `${now.date}T18:00` }] : []),
    { label: WORDS.later.morning, due: `${tomorrow}T09:00` },
    ...(monday > tomorrow ? [{ label: WORDS.later.monday, due: `${monday}T09:00` }] : []),
  ];
}

/** What the clock says in an hour. The reminder service rounds up to a whole minute. */
export function inAnHour(zone: string, now = Date.now()): string {
  return wallNow(zone, new Date(now + 3600_000 + 59_999)).time;
}

export function putBack(taken: string, box: string): string {
  return box.trim() ? `${taken}\n\n${box}` : taken;
}

/** "Goes out tomorrow at 09:00". */
export function goesOut(next: string, zone: string, now = new Date()): string {
  const when = whenWords(new Date(next), zone, now);
  return WORDS.toasts.message_later.replace("{when}", /^To/.test(when) ? when.charAt(0).toLowerCase() + when.slice(1) : when);
}
