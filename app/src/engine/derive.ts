import { type Ask, collect } from "../asks";
import type { State } from "../tokens";
import type { EngineState } from "./engine";

/**
 * What he is doing, for his face and the working line. A hub that refused this device is
 * trouble; any turn the hub runs, from any client, is thinking; a reply that just landed is
 * speaking; him typing is listening.
 */
export function doing(s: EngineState, typing = false): State {
  if (s.link === "refused") return "trouble";
  if (s.sending || s.busy.length || Object.keys(s.turns).length) return "thinking";
  if (s.speaking) return "speaking";
  if (typing) return "listening";
  return "resting";
}

/** What waits on him, the same on every screen: the list, the pill and the dots. */
export function asks(s: EngineState): Ask[] {
  return collect(s.needs, s.questions, s.tasks, new Set(s.answered));
}

export function needsYou(s: EngineState): number {
  return asks(s).length;
}
