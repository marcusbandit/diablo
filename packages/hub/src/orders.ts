/** Standing orders: docs/orders.md and docs/api.md, "Standing orders". */

import type { ScheduleRun } from "./schedules";

/** One thing an order may do without asking, and to whom or where. */
export type OrderGrant = { do: string; to: string };

export type OrderField = { name: string; label: string; options: [string, string][] };

/** A kind of thing that can start one. who names the field with who it is from, "" where nobody else can write it. */
export type OrderTrigger = { kind: string; title: string; what: string; who: string; fields: OrderField[] };

export type OrderParts = {
  title: string;
  text: string;
  kind: string;
  filters: Record<string, string>;
  only_if: string;
  may: OrderGrant[];
  /** Most runs a day. */
  cap: number;
  model: string;
  effort: string;
  lands: "room" | "history";
  notify: boolean;
};

export type Order = OrderParts & {
  id: number;
  status: "active" | "paused";
  created: number;
  /** What it starts on, in words. */
  when: string;
  may_words: string[];
  /** False when the part of the hub that tells of it is off. */
  there: boolean;
  /** The newest thing it fits, which a try runs on, "" for none yet. */
  newest: string;
  /** Its runs today. */
  today: number;
  last: ScheduleRun | null;
};

export type OrderList = { orders: Order[]; triggers: OrderTrigger[]; may: { do: string; title: string }[]; reads: { do: string; title: string }[]; writable: boolean };
export type NewOrder = Pick<OrderParts, "text" | "kind"> & Partial<OrderParts>;
