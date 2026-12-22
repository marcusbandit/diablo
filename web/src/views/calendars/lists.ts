import type { AccountKind, CalendarAccount, Planned } from "@diablo/hub";

/** The account that was not there before. */
export const added = (before: CalendarAccount[], now: CalendarAccount[]) => now.find((a) => !before.some((b) => b.id === a.id));

/** The colours he picks from, those the hub gives out (hub/parts/calendar/store.py). */
export const COLORS = ["#7fb3d4", "#6fc49a", "#e0915a", "#a98fe0", "#d8c48c", "#f29ba8", "#6fc4c4", "#c48cc4"];

export type Provider = "icloud" | "fastmail" | "other";
export const PROVIDERS: Record<Provider, { address: string; open: string }> = {
  icloud: { address: "https://caldav.icloud.com/", open: "https://account.apple.com/account/manage" },
  fastmail: { address: "https://caldav.fastmail.com/", open: "https://app.fastmail.com/settings/security" },
  other: { address: "", open: "" },
};
export const FEED_SETTINGS = "https://calendar.google.com/calendar/r/settings";

export const signs = (kind: AccountKind): kind is "google" | "outlook" => kind === "google" || kind === "outlook";

/** The day after a day, both as 2026-12-24. */
export function dayAfter(day: string, days = 1): string {
  const at = new Date(`${day}T12:00:00Z`);
  at.setUTCDate(at.getUTCDate() + days);
  return at.toISOString().slice(0, 10);
}

export type Day = { day: string; entries: Planned[] };

/** A night belongs to the day it begins on: it ends the next morning. */
const night = (e: Planned) => !!e.at && !!e.end && e.end <= "12:00" && e.until === dayAfter(e.day);

/** What an entry is on one of its days: from when on its first, until when on its last, all day between them. */
function on(e: Planned, day: string): Planned {
  if (!e.at || !e.until || e.until === e.day || night(e)) return e;
  if (day === e.day) return { ...e, end: "" };
  return day === e.until && e.end ? { ...e, at: "00:00" } : { ...e, at: "", end: "" };
}

/** What is planned, by day from today on. Something that takes several days stands on each of them. */
export function byDay(today: string, entries: Planned[], days = 7): Day[] {
  return Array.from({ length: days }, (_, i) => dayAfter(today, i))
    .map((day) => ({
      day,
      entries: entries
        .filter((e) => e.day <= day && (e.until || e.day) >= day && (e.day === day || !night(e)))
        .map((e) => on(e, day))
        .sort((a, b) => a.at.localeCompare(b.at)),
    }))
    .filter((d) => d.entries.length);
}

/** The account he signed in to since then: a new one, the one he did it for once it works again, or the one the hub says he came back to. */
export function signedInSince(before: CalendarAccount[], now: CalendarAccount[], kind: AccountKind, id?: string, came?: string): CalendarAccount | undefined {
  const had = new Map(before.map((a) => [a.id, a]));
  return now.find((a) => {
    if (a.kind !== kind || a.signed_out || (id && a.id !== id)) return false;
    const old = had.get(a.id);
    return !old || old.signed_out || a.id === came;
  });
}

/** What it could look like, for a hub that knows of nothing yet. */
export function sample(today = new Date().toISOString().slice(0, 10)): { today: string; entries: Planned[] } {
  const one = (over: Partial<Planned>): Planned => ({ kind: "event", title: "", day: today, until: "", at: "", end: "", source: "Home", color: COLORS[0]!, note: "", unconfirmed: false, ...over });
  return {
    today,
    entries: [
      one({ title: "Dentist", at: "10:00", end: "10:30" }),
      one({ title: "Lunch with Alex", at: "12:30", end: "13:15", source: "Work", color: COLORS[1] }),
      one({ title: "Lecture", day: dayAfter(today), at: "09:00", end: "11:00", source: "School", color: COLORS[2] }),
    ],
  };
}
