import { MAIN } from "./engine/engine";
import type { Approval, Question, Task } from "./engine/wire";
import { S } from "./strings";

/** One option of an ask, with whether it is the one he would pick. */
export type Choice = { label: string; description: string; recommended: boolean };

/**
 * Anything that waits on him, in one shape: a question Diablo asked (a mail approval is one too),
 * or a task card stopped on a question from the work it runs.
 */
export type Ask = {
  /** `q:<question id>` or `t:<task id>:<request>`, stable while the same thing is asked. */
  key: string;
  from: "question" | "task";
  /** The small line above it: Question, Mail, or the task's title. */
  kind: string;
  question: string;
  options: Choice[];
  /** The option he would pick, or null. */
  recommended: number | null;
  multi: boolean;
  /** Whether his own words are taken as an answer. */
  words: boolean;
  /** Where the answer's turn runs. */
  section: string;
  /** Unix seconds, for ordering. */
  created: number;
  /** On an approval, what the yes does, as the hub shows it. */
  approval?: Approval;
  /** The option Always answers with, or null when the hub offers no Always on it. */
  always: number | null;
  q?: Question;
  task?: Task;
};

/** A, B, C: the letter an option goes by. */
export const letter = (index: number): string =>
  index < 26 ? String.fromCharCode(65 + index) : letter(Math.floor(index / 26) - 1) + String.fromCharCode(65 + (index % 26));

const isMail = (q: Question) => q.header === "Mail" || String(q.conv ?? "").startsWith("mail-approval");

export function fromQuestion(q: Question): Ask {
  const recommended = typeof q.recommended === "number" && q.recommended >= 0 && q.recommended < (q.options?.length ?? 0) ? q.recommended : null;
  return {
    key: `q:${q.id}`,
    from: "question",
    kind: isMail(q) ? S.kind.mail : q.header && q.header !== "Question" ? q.header : S.kind.question,
    question: q.question,
    options: (q.options ?? []).map((o, i) => ({ label: o.label, description: o.description ?? "", recommended: i === recommended })),
    recommended,
    multi: !!q.multi,
    words: !!q.allow_text,
    section: q.section ?? MAIN,
    created: q.created ?? 0,
    approval: q.approval ?? undefined,
    always: alwaysOption(q),
    q,
  };
}

/** The option an Always answers with: the hub's yes, when it offers Always and that option exists. */
function alwaysOption(q: Question): number | null {
  const a = q.approval;
  if (!a?.always || q.multi) return null;
  const yes = typeof a.approve === "number" ? a.approve : 0;
  return yes >= 0 && yes < (q.options?.length ?? 0) ? yes : null;
}

/** The ask a waiting card carries, or null when it carries none. */
export function fromTask(t: Task): Ask | null {
  const a = t.ask;
  if (t.state !== "waiting" || !a || !a.question) return null;
  const options = (a.options ?? []).map((o) => ({ label: o.label, description: o.description ?? "", recommended: !!o.recommended }));
  const pick = options.findIndex((o) => o.recommended);
  return {
    key: `t:${t.id}:${a.id || a.question}`,
    from: "task",
    kind: S.kind.task(t.title),
    question: a.question,
    options,
    recommended: pick >= 0 ? pick : null,
    multi: !!a.multi,
    words: true,
    section: MAIN,
    created: t.updated_at ?? t.started_at ?? 0,
    always: null,
    task: t,
  };
}

/**
 * Everything that waits on him, newest first: questions, then the asks of waiting cards. A card
 * whose ask he already answered here stays out until it asks something else.
 */
export function collect(questions: Question[], tasks: Task[], answered: ReadonlySet<string> = new Set()): Ask[] {
  const out = [...questions.map(fromQuestion), ...tasks.map(fromTask).filter((a): a is Ask => a != null)];
  return out.filter((a) => !answered.has(a.key)).sort((a, b) => b.created - a.created);
}

/** One the den can answer with a tap: a single pick among a few short options. */
export function simple(ask: Ask): boolean {
  return !ask.multi && ask.options.length > 0 && ask.options.length <= 4 && ask.options.every((o) => o.label.length <= 28);
}

/** The picks after a tap on option `index`: one replaces the other, or toggles in a multi. */
export function toggle(picked: number[], index: number, multi: boolean): number[] {
  if (!multi) return picked.length === 1 && picked[0] === index ? [] : [index];
  return picked.includes(index) ? picked.filter((i) => i !== index) : [...picked, index].sort((a, b) => a - b);
}

/** Whether a set of picks and words makes an answer at all. */
export function ready(ask: Ask, picked: number[], words: string): boolean {
  return picked.length > 0 || (ask.words && words.trim().length > 0);
}

/** His answer in words: the labels he picked, then what he wrote. */
export function answerText(ask: Ask, picked: number[], words: string): string {
  const labels = picked.map((i) => ask.options[i]?.label).filter(Boolean);
  return [labels.join(", "), words.trim()].filter(Boolean).join(". ");
}

/** The line that carries a task's answer to Diablo, who passes it on to the work that asked. */
export function taskLine(ask: Ask, picked: number[], words: string): string {
  return S.ask.forTask(ask.task?.title ?? ask.kind, answerText(ask, picked, words));
}

/** How a settled question ended, in a few words. */
export function settledLine(q: Question): string {
  if (q.state === "answered") {
    if (q.answer?.source === "always" && q.answer.because) return q.answer.because;
    const labels = q.answer?.labels?.length
      ? q.answer.labels.join(", ")
      : (q.answer?.choices ?? []).map((i) => q.options?.[i]?.label).filter(Boolean).join(", ");
    const picked = q.answer?.always ? S.ask.withAlways(labels) : labels;
    const said = [picked, q.answer?.text?.trim()].filter(Boolean).join(". ");
    return said ? S.ask.picked(said) : S.ask.answered;
  }
  if (q.state === "expired") return S.ask.expired;
  if (q.state === "superseded") return S.ask.superseded;
  return S.ask.cancelled;
}
