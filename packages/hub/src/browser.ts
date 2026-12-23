/** His own browser: docs/api.md, "Browser". */

export type BrowserStep = "install" | "try";

export type BrowserPage = { id: number; at: number; site: string; title: string };

/** Something he pressed there after a yes. */
export type BrowserDeed = { id: string; at: number; site: string; what: string };

/** A page he was asked to take over, and the card that waits on it. */
export type BrowserWait = { conv: string; question: string; site: string; why: "login" | "captcha" | "other"; words: string };

/** A site his browser is signed in to. */
export type BrowserLogin = { site: string; since: number; used: number };

/** What he saved for his browser to type. Of a login only the start of its name, of a card its last four digits. */
export type BrowserVault = { logins: { id: string; site: string; name: string; code: boolean; refused: boolean }[]; cards: { id: string; name: string; until: string }[]; kept?: number; found?: number; broken?: boolean; lost?: boolean };

export type BrowserKeep = { login: { site: string; name: string; password: string; seed?: string } } | { card: { number: string; month: number; year: number; holder?: string } } | { csv: string };

/** The page he has in his hands. `writes` says whether what he types lands in a field, and whether that one hides it, and `field`
 * which one it is. `hold` names this taking over and goes with all he does. `n` counts up. */
export type BrowserView = { hold: string; n: number; address: string; title: string; writes: "" | "text" | "secret"; field: string; dialog: { text: string; kind: string } | null; width: number; height: number };

/** One thing he does on it. `x` and `y` run from 0 to 1. */
export type BrowserTouch =
  | { do: "tap"; x: number; y: number }
  | { do: "scroll"; x: number; y: number; dx: number; dy: number }
  | { do: "type" | "key"; text: string }
  | { do: "back" | "reload" }
  | { do: "answer"; yes: boolean; text?: string };

/** `box` is the computer it runs on or would run on, and `step` what the setup does now. */
export type OwnBrowser = {
  state: "new" | "working" | "ready";
  step: BrowserStep | "";
  steps: BrowserStep[];
  problem: string;
  box: string;
  boxes: string[];
  on: boolean;
  pages: BrowserPage[];
  done: BrowserDeed[];
  waits: BrowserWait | null;
};
