/** Standing orders: docs/orders.md and docs/api.md, "Standing orders". */

import type { ScheduleRun } from "./schedules";

/** One thing an order may do without asking, and to whom or where. */
/** `given` is all of a call or a meeting, which his yes fixed down to the last word. */
export type OrderGrant = { do: string; to: string; given?: Record<string, string | number> };

export type OrderField = { name: string; label: string; options: [string, string][] };

/** A kind of thing that can start one. who names the field with who it is from, "" where nobody else can write it. */
export type OrderTrigger = { kind: string; title: string; what: string; who: string; fields: OrderField[] };

/** For kind connection.poll: which tool of a connection is called every so many minutes, and what tells one thing it lists
 *  from another. changed starts it on a changed thing too. */
export type OrderLook = { tool: string; arguments: Record<string, unknown>; every: number; key: string; changed: boolean };
export type OrderTool = { tool: string; title: string; inputs: string[]; required: string[] };

export type OrderParts = {
  title: string;
  text: string;
  kind: string;
  filters: Record<string, string>;
  only_if: string;
  look: OrderLook | Record<string, never>;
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
  /** How its looks at a connection go today, null for one that waits on something else. */
  looks: { count: number; cap: number; at: number; error: string } | null;
  last: ScheduleRun | null;
};

export type OrderList = { orders: Order[]; triggers: OrderTrigger[]; may: { do: string; title: string }[]; reads: { do: string; title: string }[]; looks: { least: number; tools: OrderTool[] }; writable: boolean };
export type NewOrder = Pick<OrderParts, "text" | "kind"> & Partial<OrderParts>;

/** A call of a web address: "taken" started an order; the others say in why what became of it. */
export type HookCall = { at: number; state: "taken" | "unused" | "signature" | "busy" | "large"; title: string; why: string };
/** A web address programs can call (hub/parts/orders/hooks.py). signed says that it wants signed calls. */
export type Hook = { id: number; name: string; created: number; signed: boolean; calls: HookCall[] };
