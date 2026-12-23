import { useMemo, useSyncExternalStore } from "react";

import { type Ask, collect, taskLine } from "./asks";
import type { EngineState } from "./engine/engine";
import type { Task } from "./engine/wire";
import { S } from "./strings";
import { stillNeeded, withAnswers } from "./tasks";
import { engine, useEngine } from "./useEngine";

/**
 * Answers on their way, across screens: an ask leaves the list the moment he answers, and if the
 * hub refuses, it comes back with the reason under it, wherever it shows next. A task's answer
 * goes to Diablo as a line in Talk; the card keeps waiting until its thread takes it, so the
 * engine remembers the ask as answered until the card asks something else.
 */
type Held = { failed: ReadonlyMap<string, string> };

let held: Held = { failed: new Map() };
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

/**
 * Answers an ask with picks and his own words, or with Always on an approval that offers it (the
 * hub's yes, and a standing rule there). Null when the hub took it, else why not.
 */
export async function answer(ask: Ask, picked: number[], words: string, always = false): Promise<string | null> {
  const failed = new Map(held.failed);
  failed.delete(ask.key);
  if (ask.from === "task") {
    change({ failed });
    if (ask.card && picked.length === 1 && ask.options[picked[0]]?.dismiss && !words.trim()) {
      const refused = await engine.dismissTask(ask.card);
      if (refused) change({ failed: new Map([...held.failed, [ask.key, refused]]) });
      return refused;
    }
    await engine.send(taskLine(ask, picked, words), ask.section, ask.key);
    return null;
  }
  change({ failed });
  if (!ask.q) return S.ask.gone;
  const text = ask.words ? words.trim() : "";
  const error = await engine.answer(ask.q, always && ask.always != null ? { choices: [ask.always], always: true } : { choices: picked, ...(text ? { text } : {}) });
  if (error) change({ failed: new Map([...held.failed, [ask.key, error]]) });
  return error;
}

const pickQuestions = (s: EngineState) => s.questions;
const pickNeeds = (s: EngineState) => s.needs;
const pickTasks = (s: EngineState) => s.tasks;
const pickAnswered = (s: EngineState) => s.answered;

/** Everything that waits on him right now, newest first. */
export function useAsks(): Ask[] {
  const questions = useEngine(pickQuestions);
  const tasks = useEngine(pickTasks);
  const answered = useEngine(pickAnswered);
  const needs = useEngine(pickNeeds);
  return useMemo(() => collect(needs, questions, tasks, new Set(answered)), [needs, questions, tasks, answered]);
}

const pickOnline = (s: EngineState) => s.link === "online";
const pickLines = (s: EngineState) => s.answered.map((key) => engine.answerLine(key)?.state ?? null);

/** Every task card with his answers from here counted in, the same on every screen. */
export function useTasks(): Task[] {
  const tasks = useEngine(pickTasks);
  const needs = useEngine(pickNeeds);
  const answered = useEngine(pickAnswered);
  const online = useEngine(pickOnline);
  const lines = useEngine(pickLines);
  return useMemo(() => {
    return withAnswers(stillNeeded(tasks, needs), (key) => {
      const at = answered.indexOf(key);
      if (at < 0) return null;
      const line = lines[at];
      // Online, a queued line is on its way: the hub only takes it after the step it is in.
      return line === "failed" ? "failed" : line && !online ? "queued" : "sent";
    });
  }, [tasks, needs, answered, online, lines]);
}
