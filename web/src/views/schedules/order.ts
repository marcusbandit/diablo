import type { NewOrder, Order, OrderGrant, OrderLook, OrderTool, OrderTrigger } from "@diablo/hub";

const SENDER = "sender";
export const MAIL = "mail";

export const POLL = "connection.poll";
export const EVERY = [5, 15, 30, 60, 180, 720, 1440];

/** Which tool it looks at, with what. The inputs are texts, and the hub makes of them what the tool takes. One he left alone goes back as it was. */
export type LookDraft = { tool: string; inputs: Record<string, string>; every: string; key: string; changed: boolean; was?: OrderLook };
const LOOK: LookDraft = { tool: "", inputs: {}, every: "15", key: "", changed: false };

/** What the form holds. The people it may write to and the projects it may start work in are texts, null while that is not allowed. */
export type OrderDraft = {
  title: string;
  text: string;
  kind: string;
  filters: Record<string, string>;
  only_if: string;
  look: LookDraft;
  does: string[];
  sender: boolean;
  mail: string | null;
  work: string | null;
  whole: OrderGrant[];
  cap: string;
  model: string;
  effort: string;
  lands: "room" | "history";
  notify: boolean;
};

export const CAP = 10;
export const CAP_MOST = 100;

export function emptyOrder(kind: string): OrderDraft {
  return { title: "", text: "", kind, filters: {}, only_if: "", look: LOOK, does: [], sender: false, mail: null, work: null, whole: [], cap: String(CAP), model: "", effort: "", lands: "room", notify: false };
}

const named = (may: OrderGrant[], what: string) => {
  const found = may.filter((each) => each.do === what && each.to !== SENDER);
  return found.length ? found.map((each) => each.to).filter(Boolean).join(", ") : null;
};

const asText = (value: unknown) => (typeof value === "string" ? value : Array.isArray(value) && value.every((each) => typeof each === "string") ? value.join(", ") : JSON.stringify(value));

function lookDraft(look: Order["look"]): LookDraft {
  if (!look.tool) return LOOK;
  const was = look as OrderLook;
  const { tool, every, key, changed } = was;
  return { was, tool, every: String(every), key, changed, inputs: Object.fromEntries(Object.entries(look.arguments ?? {}).map(([name, value]) => [name, asText(value)])) };
}

export function orderDraft(row: Order): OrderDraft {
  const { text, kind, filters, only_if, model, effort, lands, notify } = row;
  return {
    title: row.title, text, kind, filters, only_if, model, effort, lands, notify, look: lookDraft(row.look), cap: String(row.cap),
    does: row.may.filter((each) => !each.given && !["send_mail", "start_work"].includes(each.do)).map((each) => each.do),
    sender: row.may.some((each) => each.do === "send_mail" && each.to === SENDER), mail: named(row.may, "send_mail"), work: named(row.may, "start_work"),
    whole: row.may.filter((each) => each.given),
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
    ...d.whole,
    ...(d.work !== null && !work.length && hasRepo(trigger) ? [{ do: "start_work", to: "" }] : []),
  ];
}

/** Whether the look names a tool and all it needs. */
const lookReady = (look: LookDraft, tools: OrderTool[]) => {
  const tool = tools.find((each) => each.tool === look.tool);
  return look.tool !== "" && (!tool || tool.required.every((name) => (look.inputs[name] ?? "").trim() !== ""));
};

/** Whether there is enough in it to save. */
export function orderReady(d: OrderDraft, trigger?: OrderTrigger, tools: OrderTool[] = []): boolean {
  const cap = Number(d.cap);
  return Boolean(trigger) && (d.kind !== POLL || lookReady(d.look, tools)) && d.text.trim() !== "" && Number.isInteger(cap) && cap >= 1 && cap <= CAP_MOST && (d.mail === null || listed(d.mail).length > 0)
    && (d.work === null || listed(d.work).length > 0 || hasRepo(trigger));
}

function lookOf(look: LookDraft): OrderLook {
  const inputs = Object.entries(look.inputs).map(([name, value]) => [name, value.trim()] as const).filter(([, value]) => value);
  const had = look.was?.tool === look.tool ? look.was.arguments ?? {} : {};
  return { tool: look.tool, arguments: Object.fromEntries(inputs.map(([name, value]) => [name, name in had && asText(had[name]) === value ? had[name] : value])), every: Number(look.every), key: look.key.trim(), changed: look.changed };
}

const sameLook = (look: LookDraft) => look.was !== undefined && JSON.stringify(lookOf(look)) === JSON.stringify(lookOf(lookDraft(look.was)));

export function orderOf(d: OrderDraft, trigger?: OrderTrigger): NewOrder {
  const known = new Set(trigger?.fields.map((field) => field.name));
  return {
    title: d.title.trim(), text: d.text.trim(), kind: d.kind, only_if: d.only_if.trim(), cap: Number(d.cap), may: mayOf(d, trigger),
    filters: Object.fromEntries(Object.entries(d.filters).map(([name, value]) => [name, value.trim()] as const).filter(([name, value]) => value && known.has(name))),
    model: d.model, effort: d.effort, lands: d.lands, notify: d.notify,
    ...(d.kind === POLL && !sameLook(d.look) ? { look: lookOf(d.look) } : {}),
  };
}
