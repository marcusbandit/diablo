import { useMemo, useSyncExternalStore } from "react";

import { type Ask, collect, taskLine } from "./asks";
import type { EngineState } from "./engine/engine";
import { S } from "./strings";
import { engine, useEngine } from "./useEngine";

/**
 * Answers on their way, across screens: an ask leaves the list the moment he answers, and if the
 * hub refuses, it comes back with the reason under it, wherever it shows next. A task's answer
 * goes to Diablo as a line in Talk; the card keeps waiting until its thread takes it, so the ask
 * he already answered stays out of the list until the card asks something else.
 */
type Held = { failed: ReadonlyMap<string, string>; sent: ReadonlySet<string> };

let held: Held = { failed: new Map(), sent: new Set() };
const listeners = new Set<() => void>();

function change(next: Partial<Held>) {
  held = { ...held, ...next };
  listeners.forEach((fn) => fn());
}

const subscribe = (fn: () => void) => {
  listeners.add(fn);
  return () => void listeners.delete(fn);
};

export function useAnswers(): Held {
  return useSyncExternalStore(subscribe, () => held, () => held);
}

/** Answers an ask with picks and his own words. Null when the hub took it, else why not. */
export async function answer(ask: Ask, picked: number[], words: string): Promise<string | null> {
  const failed = new Map(held.failed);
  failed.delete(ask.key);
  if (ask.from === "task") {
    change({ failed, sent: new Set([...held.sent, ask.key]) });
    await engine.send(taskLine(ask, picked, words), ask.section);
    return null;
  }
  change({ failed });
  if (!ask.q) return S.ask.gone;
  const text = ask.words ? words.trim() : "";
  const error = await engine.answer(ask.q, { choices: picked, ...(text ? { text } : {}) });
  if (error) change({ failed: new Map([...held.failed, [ask.key, error]]) });
  return error;
}

const pickQuestions = (s: EngineState) => s.questions;
const pickTasks = (s: EngineState) => s.tasks;

/** Everything that waits on him right now, newest first. */
export function useAsks(): Ask[] {
  const questions = useEngine(pickQuestions);
  const tasks = useEngine(pickTasks);
  const { sent } = useAnswers();
  return useMemo(() => collect(questions, tasks, sent), [questions, tasks, sent]);
}
