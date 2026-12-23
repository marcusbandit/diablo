/** Phone calls he makes, and what is said in them: docs/api.md, "Talking to others" and "Calls". */

export type TalkLine = { id: number; at: number; who: "they" | "he" | "owner" | "note"; name: string; text: string };

/** What is being said right now, before it is a line. Empty while nobody speaks. */
export type TalkNow = { who?: TalkLine["who"]; name?: string; text?: string };

/** A conversation with somebody who is not him. `kept` is false once its words were deleted. */
export type Talk = {
  id: string;
  kind: string;
  title: string;
  about: string;
  language: string;
  state: "open" | "over";
  created: number;
  began: number | null;
  ended: number | null;
  why: string;
  result: string;
  kept: boolean;
  live: boolean;
  now: TalkNow;
  lines: TalkLine[];
};

export type PhoneCall = {
  id: string;
  state: "waiting" | "calling" | "talking" | "done" | "failed";
  number: string;
  who: string;
  why: string;
  /** The id of its Talk, empty before there is one. */
  dialogue: string;
  expected: number;
  /** Null while nobody knows it; `expected` is then what counts. */
  cost: number | null;
  problem: string;
  result: string;
  created: number;
  answered: number | null;
  ended: number | null;
};

/** Who carries a call. `own` is one whose server and price he writes himself, and `locked` says whether the sound is encrypted. */
export type PhoneProvider = { id: string; name: string; own: boolean; locked: boolean; month: number; minute: number; page: string };

export type Calls = {
  on: boolean;
  ready: boolean;
  /** Whether he signed in to a phone account. */
  account: boolean;
  provider: string;
  user: string;
  caller: string;
  host: string;
  price: number | null;
  providers: PhoneProvider[];
  checked: string;
  speech_minute: number;
  month_cap: number;
  most_minutes: number;
  spent: number;
  abroad: { number: string; price: number }[];
  lacks: { id: string; label: string }[];
  recent: PhoneCall[];
};

export type CallsChange = { on?: boolean; month_cap?: number; most_minutes?: number; abroad?: { number: string; price: number }[] };

export type PhoneAccount = { provider: string; user: string; password: string; caller: string; host?: string; price?: number };
