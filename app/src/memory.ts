import { MAIN } from "./engine/engine";
import type { FactSource, MemoryFact, MemoryGroup, Stage } from "./engine/wire";
import { S } from "./strings";

const DAY = 86400;

/** How long ago, as short as the list allows: today, 3 d, 2 w, 4 mo, 1 y. Unix seconds. */
export function ago(ts: number, now: number): string {
  const days = Math.floor(Math.max(0, now - ts) / DAY);
  if (days < 1) return S.ago.today;
  if (days < 7) return S.ago.days(days);
  if (days < 30) return S.ago.weeks(Math.floor(days / 7));
  if (days < 365) return S.ago.months(Math.floor(days / 30));
  return S.ago.years(Math.floor(days / 365));
}

/** A day as he says it: 4 Nov, with the year only when it is not this one. */
export function day(ts: number, now: number): string {
  const d = new Date(ts * 1000);
  const year = d.getFullYear() === new Date(now * 1000).getFullYear() ? "" : ` ${d.getFullYear()}`;
  return `${d.getDate()} ${S.months[d.getMonth()]}${year}`;
}

/** When the fact last moved: when it was let go, or when it was last written. */
export const when = (f: Pick<MemoryFact, "ts" | "let_go">) => f.let_go ?? f.ts;

/** The band over one memory: how sure he is, and how he came to hold it when that says more. */
export function bandLine(f: Pick<MemoryFact, "stage" | "stage_label" | "about">): string {
  return f.stage === "mentioned" ? f.stage_label : `${f.stage_label}${S.live.sep}${f.about}`;
}

/** Whether this app can open the line a memory came from: only the main conversation, for now. */
export const opensInTalk = (s: FactSource) => s.section === MAIN;

/** The stages shown open when the page opens; what he let go waits folded. */
export const OPEN_AT_FIRST: Record<Stage, boolean> = { mentioned: true, learned: true, confirmed: true, let_go: false };

/** The list's sections: every stage that has a match, its rows only while it is open. */
export function sections(groups: MemoryGroup[], open: Record<Stage, boolean>, searching: boolean) {
  return groups
    .filter((g) => g.facts.length > 0)
    .map((g) => ({ group: g, data: open[g.stage] || searching ? g.facts : [] }));
}
