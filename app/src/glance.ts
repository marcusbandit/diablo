import type { Reminder, Task, Trip } from "./engine/wire";
import { type Flight, type Leg, parseFlight } from "./flight";
import type { Groceries } from "./groceries";
import { S } from "./strings";
import type { Stack } from "./tasks";
import type { Usage } from "./usage";

/** A reminder still to come, with when it fires in unix seconds. */
export type Upcoming = { id: string; text: string; due: number; repeats: string };

/** What the den's panels draw: null until the hub first answered for that panel. */
export type Glance = { reminders: Reminder[] | null; groceries: Groceries | null; trip: Trip | null; usage: Usage | null };

/** Reminders still to come, soonest first. One without a time or a text is left out. */
export function upcoming(rows: Reminder[], now: number): Upcoming[] {
  return rows
    .map((r) => ({
      id: String(r.id),
      text: (r.text ?? "").trim(),
      due: r.next_due_utc ? Date.parse(r.next_due_utc) / 1000 : NaN,
      repeats: r.repeats && r.repeats !== "once" ? r.repeats : "",
    }))
    .filter((r) => r.text && Number.isFinite(r.due) && r.due > now)
    .sort((a, b) => a.due - b.due);
}

/** How long until `due`, as exact as it matters: "2 d 4 h", "5 h 12 min", "12 min 5 s", "40 s". */
export function countdown(due: number, now: number): string {
  const s = Math.max(0, Math.floor(due - now));
  const { d, h, min, sec } = S.glance.unit;
  if (s < 60) return sec(s);
  if (s < 3600) return `${min(Math.floor(s / 60))} ${sec(s % 60)}`;
  if (s < 86400) {
    const m = Math.floor((s % 3600) / 60);
    return m ? `${h(Math.floor(s / 3600))} ${min(m)}` : h(Math.floor(s / 3600));
  }
  const hours = Math.floor((s % 86400) / 3600);
  return hours ? `${d(Math.floor(s / 86400))} ${h(hours)}` : d(Math.floor(s / 86400));
}

/** Whether a countdown to `due` shows seconds, so its clock has to tick every second. */
export const ticksBySecond = (due: number, now: number) => due - now < 3600;

/** The list at a glance: how many to buy and the first few names. */
export function shopping(g: Groceries, shown = 3): { count: number; top: string[]; more: number } {
  const count = g.need.length;
  return { count, top: g.need.slice(0, shown).map((x) => x.name), more: Math.max(0, count - shown) };
}

/** Work at a glance: what waits on him first, then what runs, and how many more the full list holds. */
export function work(s: Stack, shown = 3): { cards: Task[]; more: number } {
  const all = [...s.waiting, ...s.running];
  return { cards: all.slice(0, shown), more: Math.max(0, all.length - shown) };
}

/** The trip as the den draws it: the booking and its next leg, or null when nothing in it can be drawn. */
export function nextLeg(trip: Trip | null): { flight: Flight; leg: Leg } | null {
  if (!trip || !trip.flight) return null;
  const flight = parseFlight(trip.flight);
  if (!flight.legs.length) return null;
  const raw = Array.isArray(trip.flight.legs) ? trip.flight.legs : [];
  const leg = parseFlight({ legs: [raw[trip.leg | 0]] }).legs[0];
  return leg ? { flight, leg } : null;
}
