import { asks, doing } from "./engine/derive";
import { cause } from "./engine/hubload";
import type { EngineState } from "./engine/engine";
import { type Mood, mood } from "./mood";
import type { State } from "./tokens";
import { useEngine } from "./useEngine";

export const moodOf = (s: EngineState, typing = false): Mood => mood(doing(s, typing), asks(s).length, s.link, cause(s.hubWatch, Date.now()));

export const useMood = (typing = false): Mood => useEngine((s) => moodOf(s, typing));

export const useDoing = (typing = false): State => useEngine((s) => doing(s, typing));
