import { fromTask } from "./asks";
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

/** When a card last changed, in unix seconds; on a waiting card, when it began to wait. */
export const changed = (t: Task) => t.updated_at ?? t.started_at ?? 0;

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

/** Where his answer to an ask is: taken by the hub, still on this device, or refused. */
export type Carried = "sent" | "queued" | "failed";

/**
 * The cards with his own answers counted in: one he answered here runs on until its thread takes
 * the answer or asks something else. An answer the hub refused leaves the card waiting on him.
 */
export function withAnswers(tasks: Task[], carried: (key: string) => Carried | null): Task[] {
  return tasks.map((t) => {
    const ask = fromTask(t);
    const at = ask && carried(ask.key);
    if (!at || at === "failed") return t;
    return { ...t, state: "working", ask: null, step: at === "sent" ? S.work.sent : S.work.unsent };
  });
}

/** The Work page's four groups. */
export type Board = {
  /** Stopped on him. */
  needs: Task[];
  /** Working, then queued. */
  running: Task[];
  failed: Task[];
  done: Task[];
};

/** Every card on the Work page by group. */
export function board(tasks: Task[], now: number): Board {
  const s = stack(tasks, now);
  return {
    needs: s.waiting,
    running: s.running,
    failed: s.finished.filter((t) => t.state === "failed"),
    done: s.finished.filter((t) => t.state === "done"),
  };
}

/** The board in one line, his first: "1 needs you · 2 running · 1 failed", or null when it is empty. */
export function boardLine(b: Board): string | null {
  const parts = [
    b.needs.length ? S.tasks.needs(b.needs.length) : "",
    b.running.length ? S.work.run(b.running.length) : "",
    b.failed.length ? S.tasks.failed(b.failed.length) : "",
    b.done.length ? S.tasks.done(b.done.length) : "",
  ].filter(Boolean);
  return parts.length ? parts.join(S.live.sep) : null;
}

/** Whether a card that works is young enough to count in seconds. */
export function young(tasks: Task[], now: number): boolean {
  return tasks.some((t) => t.state === "working" && t.started_at != null && now - t.started_at < 60);
}

/** How long a card has run, or ran: "4 min". */
export function taskTime(t: Task, now: number): string {
  if (!t.started_at) return "";
  const end = (t.state === "done" || t.state === "failed") && t.finished_at ? t.finished_at : now;
  return elapsed(end - t.started_at);
}
