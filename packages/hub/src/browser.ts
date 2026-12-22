/** His own browser: docs/api.md, "Browser". */

export type BrowserStep = "install" | "try";

export type BrowserPage = { id: number; at: number; site: string; title: string };

/** Something he pressed there after a yes. */
export type BrowserDeed = { id: string; at: number; site: string; what: string };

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
};
