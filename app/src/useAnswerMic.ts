import { useCallback, useEffect, useReducer, useRef, useState, useSyncExternalStore } from "react";

import { AUTO_WAIT_MS } from "./autoMic";
import { endsConfirmed } from "./confirm";
import { hearing, MIC_OFF, mic as step, type Mic } from "./practiceIO";
import { ears, type Listen } from "./practiceVoice";
import type { Asked, Spoken } from "./practiceVoice.types";

/** Waits until the coach has stopped talking, so the microphone never hears it. */
function quiet(): Promise<void> {
  if (!ears.saying.get()) return Promise.resolve();
  return new Promise((done) => {
    let off: () => void = () => undefined;
    const end = () => {
      off();
      clearTimeout(late);
      done();
    };
    const late = setTimeout(end, 1500);
    off = ears.saying.subscribe(() => {
      if (!ears.saying.get()) end();
    });
  });
}

let prompted = false;

export type Said = "unheard" | "failed" | null;

/**
 * His voice as an answer: a tap opens the microphone, it stays open through his pauses, a second tap sends
 * what he said, or, hands free, saying that he confirms does. The coach is hushed first. onText gets the words once they are written down, with what heard
 * them. asked is the question that is open.
 */
export function useAnswerMic(speaking: boolean, asked: Asked | null, onText: (text: string, spoken: Spoken | null) => void, handsFree = false) {
  const [now, send] = useReducer(step, speaking ? ({ phase: "ready" } as Mic) : MIC_OFF);
  const [said, setSaid] = useState<Said>(null);
  const live = useRef<Listen | null>(null);
  const wanted = useRef(0);
  const gone = useRef(false);
  const text = useRef(onText);
  text.current = onText;
  const free = useRef(handsFree);
  free.current = handsFree;
  const question = useRef(asked);
  question.current = asked;
  const phase = useRef(now.phase);
  phase.current = now.phase;
  const saying = useSyncExternalStore(ears.saying.subscribe, ears.saying.get, () => false);

  useEffect(() => {
    send({ kind: "speaking", on: speaking });
    if (!speaking) {
      wanted.current++;
      live.current?.stop();
      live.current = null;
    }
  }, [speaking]);

  useEffect(
    () => {
      gone.current = false;
      return () => {
        gone.current = true;
        wanted.current++;
        live.current?.stop();
        live.current = null;
      };
    },
    [],
  );

  useEffect(() => {
    if (!said) return;
    const timer = setTimeout(() => setSaid(null), 4000);
    return () => clearTimeout(timer);
  }, [said]);

  const start = useCallback(async (waitMs?: number) => {
    setSaid(null);
    send({ kind: "tap" });
    const mine = ++wanted.current;
    const answer = await ears.allowed();
    if (mine !== wanted.current) return;
    send({ kind: "permission", answer });
    if (answer !== "yes") return;
    await quiet();
    if (mine !== wanted.current) return;
    ears.hush();
    let sentAloud = false;
    live.current = ears.hear({
      heard: (phase, heard) => {
        send({ kind: "heard", phase, text: heard });
        if (phase === "listening" && free.current && !sentAloud && endsConfirmed(heard)) {
          sentAloud = true;
          live.current?.finish();
        }
      },
      done: (words, why, spoken) => {
        live.current = null;
        send({ kind: "finished" });
        if (words) text.current(words, spoken ?? null);
        else setSaid(why ? "failed" : "unheard");
      },
    }, question.current, waitMs);
  }, []);

  const press = useCallback(() => {
    if (now.phase === "listening") {
      send({ kind: "tap" });
      live.current?.finish();
    } else if (now.phase === "ready" || now.phase === "refused") {
      if (saying) ears.hush();
      void start();
    }
  }, [now.phase, saying, start]);

  const auto = useCallback(() => {
    if (gone.current || !ears.woken() || (prompted && ears.may() === false)) return;
    prompted = true;
    void start(AUTO_WAIT_MS);
  }, [start]);

  const cancel = useCallback(() => {
    wanted.current++;
    live.current?.stop();
    live.current = null;
    send({ kind: "stop" });
  }, []);

  const reset = useCallback(() => {
    cancel();
    send({ kind: "speaking", on: false });
    send({ kind: "speaking", on: speaking });
  }, [cancel, speaking]);

  const pause = useCallback(() => {
    if (phase.current !== "listening" && phase.current !== "asking") return false;
    phase.current = "ready";
    cancel();
    return true;
  }, [cancel]);

  const reopen = useCallback(() => {
    if (phase.current === "ready") void start();
  }, [start]);

  return { mic: now, press, auto, cancel, reset, pause, reopen, said, open: hearing(now) };
}
