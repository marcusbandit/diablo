import type { HistoryLine } from "@diablo/hub";
import { WORDS } from "../../lib/words";

const W = WORDS.search;
const NAMES: Record<string, string> = {
  voice: W.channel_voice,
  telegram: W.channel_telegram,
  whatsapp: "WhatsApp",
  web: W.channel_web,
  phone: W.channel_phone,
  fleet: W.channel_fleet,
  schedule: W.channel_schedule,
};

/** The channels to filter by: every one the hub holds lines of, the busiest first, after one for all. */
export function channelsOf(counts: Record<string, number> = {}): { id: string; name: string }[] {
  const held = Object.entries(counts).filter(([id, n]) => id && n > 0);
  held.sort((a, b) => b[1] - a[1]);
  return [{ id: "", name: W.any_channel }, ...held.map(([id]) => ({ id, name: NAMES[id] ?? id[0].toUpperCase() + id.slice(1) }))];
}

/** Sources whose lines belong to the main room when they name none (hub/db.py MAIN_SOURCES). */
const MAIN_SOURCES = ["telegram", "fleet", "phone"];

/** The room a line of the history is shown in, or null for one from an old web chat. */
export function roomOf(line: Pick<HistoryLine, "section" | "channel">): string | null {
  return line.section || (MAIN_SOURCES.includes(line.channel) ? "diablo" : null);
}
