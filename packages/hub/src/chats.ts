/** The chat apps he can write to him in: docs/chats.md. */

export type ChatStep = { do: string[]; link: string; copy: string; fields: { key: string; label: string; choices?: { value: string; label: string }[] }[] };

export type ChatApp = {
  id: string;
  name: string;
  /** What he can do there, and what it costs him. */
  can: string[];
  costs: string[];
  steps: ChatStep[];
  state: "off" | "starting" | "on" | "problem";
  problem: string;
  /** What the bot is called there, and where he writes to it. */
  bot: string;
  link: string;
  /** Whether it is known whose account answers count from, and what that one is called. */
  owned: boolean;
  owner: string;
  /** From when that account is his, and when the code that waits for him ends, or 0. */
  since: number;
  code_until: number;
  /** Whether a code says which account is his. */
  pairs: boolean;
  /** For an app he links with his phone: what to press there, and the code to scan now, as a picture or as its text. */
  scan: { do: string[]; code: string } | null;
  delivery: string;
  can_leave: boolean;
};

/** The list after a change, and what he still has to do himself in the app. */
export type ChatApps = { apps: ChatApp[]; left: string };

export type ChatCode = { code: string; until: number };
