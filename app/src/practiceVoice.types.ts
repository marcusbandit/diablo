import type { Can } from "./practiceIO";

export type Hear = {
  heard: (phase: "listening" | "thinking", text: string) => void;
  done: (text: string, why: string | null) => void;
};

export type Listen = { finish: () => void; stop: () => void };

export type Allowed = "yes" | "no" | "never" | "none" | "insecure";

/** What a device does for practice by voice: plays the coach, and hears him. */
export type Ears = {
  can: Can;
  say: (text: string, persona: string | null) => void;
  hush: () => void;
  saying: { subscribe: (fn: () => void) => () => void; get: () => boolean };
  allowed: () => Promise<Allowed>;
  hear: (on: Hear) => Listen;
};
