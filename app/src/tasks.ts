import type { Task } from "./engine/wire";
import { elapsed } from "./live";
import { S } from "./strings";

/** How long a finished card stays in the stack when he never put it away. */
const FINISHED_SHOWN_S = 12 * 3600;

export type Stack = {
  /** Queued and working cards, the most recently changed first. */
  running: Task[];
  /** Cards stopped on him. */
  waiting: Task[];
  /** Done or failed lately and not put away, newest first. */
  finished: Task[];
};

const changed = (t: Task) => t.updated_at ?? t.started_at ?? 0;

export function stack(tasks: Task[], now: number): Stack {
  const running = tasks.filter((t) => t.state === "queued" || t.state === "working");
  running.sort((a, b) => (a.state === b.state ? 0 : a.state === "working" ? -1 : 1) || changed(b) - changed(a));
  const waiting = tasks.filter((t) => t.state === "waiting").sort((a, b) => changed(b) - changed(a));
  const finished = tasks
    .filter((t) => (t.state === "done" || t.state === "failed") && !t.seen_at && now - (t.finished_at ?? changed(t)) < FINISHED_SHOWN_S)
    .sort((a, b) => (b.finished_at ?? changed(b)) - (a.finished_at ?? changed(a)));
  return { running, waiting, finished };
}

/** The stack folded into one line: "2 working · 1 needs you", or null when it is empty. */
export function stackLine(s: Stack): string | null {
  const failed = s.finished.filter((t) => t.state === "failed").length;
  const done = s.finished.length - failed;
  const parts = [
    s.running.length ? S.tasks.working(s.running.length) : "",
    s.waiting.length ? S.tasks.needs(s.waiting.length) : "",
    failed ? S.tasks.failed(failed) : "",
    done ? S.tasks.done(done) : "",
  ].filter(Boolean);
  return parts.length ? parts.join(S.live.sep) : null;
}

/** Every card in the order the open stack lists them: his, then running, then finished. */
export function stackCards(s: Stack): Task[] {
  return [...s.waiting, ...s.running, ...s.finished];
}

/** How long a card has run, or ran: "4 min". */
export function taskTime(t: Task, now: number): string {
  if (!t.started_at) return "";
  const end = (t.state === "done" || t.state === "failed") && t.finished_at ? t.finished_at : now;
  return elapsed(end - t.started_at);
}
