import { clock, dayOf } from "./days";
import type { Shown } from "./engine/engine";
import { speakers, type Persona } from "./persona";
import { linkOf } from "./replies";
import { S } from "./strings";

export const GROUP_S = 7 * 60;

export type Sender = "you" | Persona | "system";
export type GroupLine = Pick<Shown, "id" | "role" | "ts" | "persona" | "meta">;

export type Row = {
  sender: Sender;
  head: boolean;
  last: boolean;
  day: number | null;
  unread: boolean;
};

function breaks(start: GroupLine, from: Sender, line: GroupLine, to: Sender): boolean {
  if (linkOf(line.meta)) return true;
  if (from !== to) return true;
  if (to === "system") return false;
  if (!start.ts || !line.ts) return false;
  return dayOf(start.ts) !== dayOf(line.ts) || Math.abs(line.ts - start.ts) >= GROUP_S;
}

export function arrange(lines: GroupLine[], unread: number | null = null): Row[] {
  const by = speakers(lines);
  const rows: Row[] = [];
  let start = -1;
  let day = 0;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const sender: Sender = line.role === "user" ? "you" : line.role === "assistant" ? (by[i] ?? "diablo") : "system";
    const fresh = line.ts > 0 && dayOf(line.ts) > day;
    if (fresh) day = dayOf(line.ts);
    const marked = i === unread;
    const opens = start < 0 || fresh || marked || breaks(lines[start], rows[start].sender, line, sender);
    if (opens) {
      if (i > 0) rows[i - 1].last = true;
      start = i;
    }
    rows.push({ sender, head: opens && sender !== "system", last: i === lines.length - 1, day: fresh ? line.ts : null, unread: marked });
  }
  return rows;
}

export function firstUnread(lines: GroupLine[], line: number | null): number | null {
  if (line == null) return null;
  const at = lines.findIndex((l) => l.role === "assistant" && l.id != null && l.id >= line);
  return at < 0 ? null : at;
}

export function dayTitle(ts: number): string {
  const d = new Date(ts * 1000);
  return S.days.date(d.getDate(), S.days.month[d.getMonth()], d.getFullYear());
}

export function headTime(ts: number, now: number = Date.now() / 1000): string {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  const today = new Date(now * 1000);
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (dayOf(ts) >= dayOf(now)) return clock(ts);
  if (dayOf(ts) === dayOf(yesterday.getTime() / 1000)) return S.days.yesterdayAt(clock(ts));
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(d.getDate())}/${two(d.getMonth() + 1)}/${d.getFullYear()} ${clock(ts)}`;
}
