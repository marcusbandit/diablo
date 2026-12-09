import { S } from "./strings";

const DAY_MS = 86_400_000;

/** The local calendar day of a time in unix seconds, as a number that only changes at midnight. */
export function dayOf(ts: number): number {
  const d = new Date(ts * 1000);
  return d.getFullYear() * 10_000 + (d.getMonth() + 1) * 100 + d.getDate();
}

const midnight = (ts: number) => {
  const d = new Date(ts * 1000);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
};

/**
 * The divider above a day's first line: Today, Yesterday, the weekday within the past week, then
 * the date, with the year only when it is not this year. Local time, so midnight is his midnight.
 */
export function dayLabel(ts: number, now: number = Date.now() / 1000): string {
  // Rounded, so a day of 23 or 25 hours across a clock change still counts as one.
  const back = Math.round((midnight(now) - midnight(ts)) / DAY_MS);
  const d = new Date(ts * 1000);
  // A line stamped a moment ahead of this clock is still today.
  if (back <= 0) return S.days.today;
  if (back === 1) return S.days.yesterday;
  if (back > 1 && back < 7) return S.days.weekday[d.getDay()];
  const year = d.getFullYear() === new Date(now * 1000).getFullYear() ? null : d.getFullYear();
  return S.days.date(d.getDate(), S.days.month[d.getMonth()], year);
}

/** The time of a line in unix seconds, 24 hour, local: 09:05. */
export function clock(ts: number): string {
  const d = new Date(ts * 1000);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** Which lines open a new day and so get a divider above them; a line with no time joins the one before. */
export function dayStarts(lines: { ts: number }[]): boolean[] {
  let last: number | null = null;
  return lines.map((l) => {
    if (!l.ts) return false;
    const day = dayOf(l.ts);
    const fresh = day !== last;
    last = day;
    return fresh;
  });
}
