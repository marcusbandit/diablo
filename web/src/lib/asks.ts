import type { Pending, Task, TaskAsk } from "@diablo/hub";
import { str } from "./format";

/** The main section: where a question with no section of its own was asked (hub/questions.py). */
export const MAIN_SECTION = "diablo";

/** One option; `index` is its place in the hub's own list, which is what an answer names. */
export type AskOption = { index: number; label: string; description: string; recommended: boolean };

/** The words of a question. The hub sends them as `question`; older blocks used other names. */
export function questionText(q: Pending | TaskAsk): string {
  const rec = q as Record<string, unknown>;
  return str(rec.question) || str(rec.prompt) || str(rec.text);
}

export function questionHeader(q: Pending | TaskAsk, fallback = "Question"): string {
  return str((q as Record<string, unknown>).header) || fallback;
}

/**
 * Options with the recommended one marked. A hub question names it by one 0-based index on the
 * question; a task card's ask marks it on the option itself.
 */
export function askOptions(q: Pending | TaskAsk): AskOption[] {
  const rec = q as Record<string, unknown>;
  const raw = Array.isArray(rec.options) ? rec.options : [];
  const index = typeof rec.recommended === "number" && Number.isInteger(rec.recommended) ? rec.recommended : null;
  const out: AskOption[] = [];
  raw.forEach((o, i) => {
    const opt = typeof o === "string" ? { label: o } : o && typeof o === "object" ? (o as Record<string, unknown>) : null;
    const label = opt ? str(opt.label) : "";
    if (!opt || !label) return;
    out.push({ index: i, label, description: str(opt.description), recommended: index === i || opt.recommended === true });
  });
  return out;
}

/** Whether this web client may answer it: still pending, and not asked in an old web chat (the hub refuses those with 409). */
export function answerable(q: Pending): boolean {
  return (q.state == null || q.state === "pending") && !str(q.conv).startsWith("web-");
}

/** The questions a section shows: answerable ones asked there. */
export function asksIn(list: Pending[], sectionId: string): Pending[] {
  return list.filter((q) => answerable(q) && (q.section || MAIN_SECTION) === sectionId);
}

/** The questions a typed line may answer before the ones that take only a tap. */
export function typedFirst(asks: Pending[]): Pending[] {
  return [...asks].sort((a, b) => Number(a.allow_text === false) - Number(b.allow_text === false));
}

/** The picks after a tap: a single question answers with that one, a multi one toggles it. */
export function togglePick(picked: number[], index: number, multi: boolean): number[] {
  if (!multi) return [index];
  return picked.includes(index) ? picked.filter((i) => i !== index) : [...picked, index].sort((a, b) => a - b);
}

/**
 * The line that answers a waiting task's question. The hub has no answer route for a T3 ask:
 * Diablo reads it in T3 and waits for his word in chat, so the answer goes there.
 */
/** One key per question a task card shows, so a new question on the same card starts fresh. */
export function taskAskKey(task: Pick<Task, "id">, ask: TaskAsk): string {
  return `${task.id}\u0000${ask.id}\u0000${ask.question}`;
}

export function taskAnswerText(task: Pick<Task, "title">, ask: TaskAsk, choices: number[], words: string): string {
  const options = askOptions(ask);
  const labels = choices.map((i) => options.find((o) => o.index === i)?.label).filter(Boolean);
  const said = [labels.join(", "), words.trim()].filter(Boolean).join(". ");
  return `About the task "${task.title}", asking "${ask.question}": ${said}`;
}
