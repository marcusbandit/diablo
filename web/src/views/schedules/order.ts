import type { NewOrder, Order, OrderGrant, OrderTrigger } from "@diablo/hub";

const SENDER = "sender";
export const MAIL = "mail";

/** What the form holds. The people it may write to and the projects it may start work in are texts, null while that is not allowed. */
export type OrderDraft = {
  title: string;
  text: string;
  kind: string;
  filters: Record<string, string>;
  only_if: string;
  does: string[];
  sender: boolean;
  mail: string | null;
  work: string | null;
  cap: string;
  model: string;
  effort: string;
  lands: "room" | "history";
  notify: boolean;
};

export const CAP = 10;
export const CAP_MOST = 100;

export function emptyOrder(kind: string): OrderDraft {
  return { title: "", text: "", kind, filters: {}, only_if: "", does: [], sender: false, mail: null, work: null, cap: String(CAP), model: "", effort: "", lands: "room", notify: false };
}

const named = (may: OrderGrant[], what: string) => {
  const found = may.filter((each) => each.do === what && each.to !== SENDER);
  return found.length ? found.map((each) => each.to).filter(Boolean).join(", ") : null;
};

export function orderDraft(row: Order): OrderDraft {
  const { text, kind, filters, only_if, model, effort, lands, notify } = row;
  return {
    title: row.title, text, kind, filters, only_if, model, effort, lands, notify, cap: String(row.cap),
    does: row.may.filter((each) => !["send_mail", "start_work"].includes(each.do)).map((each) => each.do),
    sender: row.may.some((each) => each.do === "send_mail" && each.to === SENDER), mail: named(row.may, "send_mail"), work: named(row.may, "start_work"),
  };
}

const listed = (words: string) => words.split(",").map((each) => each.trim()).filter(Boolean);
const hasRepo = (trigger?: OrderTrigger) => Boolean(trigger?.fields.some((field) => field.name === "repo"));

export function mayOf(d: OrderDraft, trigger?: OrderTrigger): OrderGrant[] {
  const work = d.work === null ? [] : listed(d.work);
  return [
    ...d.does.map((each) => ({ do: each, to: "" })),
    ...(d.sender && trigger?.kind === MAIL ? [{ do: "send_mail", to: SENDER }] : []),
    ...(d.mail === null ? [] : listed(d.mail).map((to) => ({ do: "send_mail", to }))),
    ...work.map((to) => ({ do: "start_work", to })),
    ...(d.work !== null && !work.length && hasRepo(trigger) ? [{ do: "start_work", to: "" }] : []),
  ];
}

/** Whether there is enough in it to save. */
export function orderReady(d: OrderDraft, trigger?: OrderTrigger): boolean {
  const cap = Number(d.cap);
  return Boolean(trigger) && d.text.trim() !== "" && Number.isInteger(cap) && cap >= 1 && cap <= CAP_MOST && (d.mail === null || listed(d.mail).length > 0)
    && (d.work === null || listed(d.work).length > 0 || hasRepo(trigger));
}

export function orderOf(d: OrderDraft, trigger?: OrderTrigger): NewOrder {
  const known = new Set(trigger?.fields.map((field) => field.name));
  return {
    title: d.title.trim(), text: d.text.trim(), kind: d.kind, only_if: d.only_if.trim(), cap: Number(d.cap), may: mayOf(d, trigger),
    filters: Object.fromEntries(Object.entries(d.filters).map(([name, value]) => [name, value.trim()] as const).filter(([name, value]) => value && known.has(name))),
    model: d.model, effort: d.effort, lands: d.lands, notify: d.notify,
  };
}
