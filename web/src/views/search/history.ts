import type { HistoryLine } from "@diablo/hub";

/** Sources whose lines belong to the main room when they name none (hub/db.py MAIN_SOURCES). */
const MAIN_SOURCES = ["telegram", "fleet", "phone"];

/** The room a line of the history is shown in, or null for one from an old web chat. */
export function roomOf(line: Pick<HistoryLine, "section" | "channel">): string | null {
  return line.section || (MAIN_SOURCES.includes(line.channel) ? "diablo" : null);
}
