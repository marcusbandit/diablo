import type { Message } from "@diablo/hub";

/**
 * Earlier versions of a message. An edit names the message it replaced in meta.edits and an answer
 * again names the reply it replaced in meta.regenerates. The hub keeps every one of them and only
 * marks them superseded, so each can be shown again.
 */

export type Row = {
  message: Message;
  /** The newest version's id: what a choice of version is kept under. */
  root: number;
  /** Where this version sits among all of them, from 1. */
  at: number;
  ids: number[];
  /** When its first version came, which is where it stands. */
  ts: number;
};

/** Which version he looks at, by the id of the newest. */
export type Picks = Record<number, number>;

export function replaces(message: Message): number | null {
  const id = message.role === "user" ? message.meta?.edits : message.meta?.regenerates;
  return typeof id === "number" ? id : null;
}

/** The ids of every version up to this one, oldest first. Stops at one the browser has not read. */
export function chain(message: Message, byId: Map<number, Message>): number[] {
  const ids = [message.id];
  let at: Message | undefined = message;
  while (at) {
    const before = replaces(at);
    if (before == null || ids.includes(before)) break;
    at = byId.get(before);
    if (at) ids.unshift(before);
  }
  return ids;
}

/** Where a message stands in the conversation. An answer given again stands where the first one did,
 * though its id is newer than the lines that came after. */
export function placeOf(message: Message, byId: Map<number, Message>): number {
  if (message.role !== "assistant" || replaces(message) == null) return message.id;
  const first = chain(message, byId)[0];
  const question = message.meta?.question;
  return replaces(byId.get(first) ?? message) != null && typeof question === "number" ? question + 0.5 : first;
}

/** The messages that stand: without what an edit withdrew or an answer again replaced. `leaving` are the
 * lines whose edit is still on its way to the hub. */
export function standing(messages: Message[], leaving: number[] = []): Message[] {
  const byId = new Map(messages.map((m) => [m.id, m]));
  const again = new Set<number | null>();
  const edits = leaving.map((from) => ({ from, to: Infinity }));
  for (const m of messages) {
    const before = replaces(m);
    if (before == null) continue;
    if (m.role === "user") edits.push({ from: before, to: m.id });
    else again.add(before);
  }
  return messages.filter(
    (m) => m.meta?.superseded_by == null && !again.has(m.id) && !edits.some((e) => m.id < e.to && placeOf(m, byId) >= e.from),
  );
}

/** The ids earlier versions point at that the browser has not read yet. */
export function unread(messages: Message[], byId: Map<number, Message>): number[] {
  const out: number[] = [];
  for (const m of messages) {
    const oldest = byId.get(chain(m, byId)[0]);
    const before = oldest ? replaces(oldest) : null;
    if (before != null && !byId.has(before)) out.push(before);
  }
  return out;
}

/** The ids of answers given again that the browser has not read. Their place is on the page, but they came
 * after the end of it. */
export function unreadAgain(messages: Message[]): number[] {
  const have = new Set(messages.map((m) => m.id));
  return messages.flatMap((m) => {
    const by = m.role === "assistant" ? m.meta?.superseded_by : null;
    return typeof by === "number" && !have.has(by) ? [by] : [];
  });
}

/** `messages` with the answers in `beyond` that take the place of one of them. */
export function withAgain(messages: Message[], beyond: Message[]): Message[] {
  const have = new Set(messages.map((m) => m.id));
  const extra = [...beyond].sort((a, b) => a.id - b.id).filter((m) => {
    const before = replaces(m);
    if (m.role !== "assistant" || before == null || !have.has(before) || have.has(m.id)) return false;
    have.add(m.id);
    return true;
  });
  return extra.length ? [...messages, ...extra] : messages;
}

/** The rows on screen: `messages` with each choice in `picks` put in. An older version of one of his
 * lines brings back what followed it then, and hides what came after the newer one. */
export function arrange(messages: Message[], all: Message[], picks: Picks): Row[] {
  const byId = new Map(all.map((m) => [m.id, m]));
  const rows: Row[] = [];
  const add = (list: Message[]): boolean => {
    for (const m of [...list].sort((a, b) => placeOf(a, byId) - placeOf(b, byId))) {
      const ids = chain(m, byId);
      const picked = picks[m.id];
      const at = picked == null ? -1 : ids.indexOf(picked);
      const shown = at < 0 ? m : byId.get(picked)!;
      rows.push({ message: shown, root: m.id, at: at < 0 ? ids.length : at + 1, ids, ts: byId.get(ids[0])?.ts ?? m.ts });
      if (shown !== m && m.role === "user") {
        add(between(all, byId, shown.id, ids[at + 1]));
        return false;
      }
    }
    return true;
  };
  add(messages);
  return rows;
}

/** What stood after `from` until `to` replaced it, without what an answer again or an edit in
 * between had replaced before that. */
function between(all: Message[], byId: Map<number, Message>, from: number, to: number): Message[] {
  const rows = all.filter((m) => m.id < to && placeOf(m, byId) > from);
  const again = new Set(rows.filter((m) => m.role === "assistant").map(replaces));
  const edits = rows.filter((m) => m.role === "user" && replaces(m) != null);
  const withdrawn = (m: Message) => edits.some((e) => m.id < e.id && placeOf(m, byId) >= replaces(e)!);
  return rows.filter((m) => !again.has(m.id) && !withdrawn(m));
}
