/** When a line he says aloud is over, for the browser, where nothing else decides it. He is given time to think: a pause is not the end. */

export type Step = "go" | "done" | "unheard";

export const QUIET_MS = 3500;
export const WAIT_MS = 9000;
export const MAX_MS = 3 * 60_000;
const ONSET_MS = 120;
const SPEECH_MIN = 0.012;
const OVER_FLOOR = 3;

/** Follows the level of the voice one frame at a time. It is done after QUIET_MS of quiet once he has spoken, unheard when he
 * never began within WAIT_MS, and never earlier than he stops: a long pause in the middle of an answer lets him go on. */
export class Endpoint {
  spoke = false;
  total = 0;
  quiet = 0;
  private voiced = 0;
  private floor = -1;

  constructor(private readonly quietMs = QUIET_MS, private readonly waitMs = WAIT_MS, private readonly maxMs = MAX_MS) {}

  frame(rms: number, ms: number): Step {
    this.total += ms;
    this.floor = this.floor < 0 ? rms : rms < this.floor ? this.floor * 0.8 + rms * 0.2 : this.floor + (rms - this.floor) * 0.001;
    const loud = rms > Math.max(SPEECH_MIN, this.floor * OVER_FLOOR);
    if (loud) {
      this.voiced += ms;
      this.quiet = 0;
    } else {
      this.quiet += ms;
      if (!this.spoke) this.voiced = 0;
    }
    if (this.voiced >= ONSET_MS) this.spoke = true;
    if (!this.spoke && this.total > this.waitMs) return "unheard";
    if (this.spoke && this.quiet >= this.quietMs) return "done";
    return this.total >= this.maxMs ? "done" : "go";
  }
}
