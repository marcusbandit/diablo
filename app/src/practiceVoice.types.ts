import type { Can } from "./practiceIO";
import type { Played } from "./replay";

export type Hear = {
  heard: (phase: "listening" | "thinking", text: string) => void;
  done: (text: string, why: string | null, spoken?: Spoken | null) => void;
};

/** The practice question an answer is for, and the language the hub expects it in, when the hub says. */
export type Asked = { id: string; hear?: string };

/** What heard an answer, when he stopped talking, and how long after that the words were there. */
export type Spoken = { by: string; ended: number; wordsMs: number };

export type Listen = { finish: () => void; stop: () => void };

export type Allowed = "yes" | "no" | "never" | "none" | "insecure";

/** What a device does for practice by voice: plays the coach, and hears him. */
export type Ears = {
  can: Can;
  say: (text: string, persona: string | null) => void;
  replay: (text: string, persona: string | null) => Promise<Played>;
  /** Plays a practice recording from the hub: the model reading of a line or his own try, cut to one mora when given. */
  clip: (which: "model" | "take", key: string, mora?: number) => Promise<Played>;
  /** Plays the recording at a path the hub gave, such as that of a word or an example. */
  recording: (path: string) => Promise<Played>;
  hush: () => void;
  saying: { subscribe: (fn: () => void) => () => void; get: () => boolean };
  allowed: () => Promise<Allowed>;
  may: () => boolean | null;
  woken: () => boolean;
  hear: (on: Hear, asked?: Asked | null, waitMs?: number) => Listen;
  /** Keeps the screen on while a hands free session runs, so the microphone keeps opening with the phone in a pocket. */
  awake: (on: boolean) => void;
};
