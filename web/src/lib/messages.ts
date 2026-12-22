import type { Block, HubEvent, Message, TurnNote, TurnStep } from "@diablo/hub";

/** Both lists together, each id once (the newer copy wins), oldest first. */
export function mergeMessages(have: Message[], incoming: Message[]): Message[] {
  const byId = new Map<number, Message>();
  for (const m of have) byId.set(m.id, m);
  for (const m of incoming) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export function blocksOf(message: Message): Block[] {
  const objects = message.meta?.objects;
  if (!Array.isArray(objects)) return [];
  return objects.filter((o): o is Block => !!o && typeof o === "object" && typeof (o as Block).kind === "string");
}

export function stepsOf(message: Message): TurnStep[] {
  const steps = message.meta?.steps;
  if (!Array.isArray(steps)) return [];
  return steps
    .filter((s) => s && typeof s === "object")
    .map((s) => ({ step: String((s as TurnStep).step ?? ""), tool: String((s as TurnStep).tool ?? "") }));
}

/** What he wrote on the way to a reply, between its steps. */
export function notesOf(message: Message): TurnNote[] {
  const notes = message.meta?.notes;
  if (!Array.isArray(notes)) return [];
  return notes.filter((n): n is TurnNote => typeof n?.text === "string" && typeof n.after === "number");
}

/** The ids of the files he sent with a line. */
export function filesOf(message: Message): string[] {
  const files = message.meta?.attachments;
  return Array.isArray(files) ? files.map((f) => f?.id).filter((id): id is string => typeof id === "string") : [];
}

export function clientIdOf(message: Message): string | null {
  const id = message.meta?.client_id;
  return id == null ? null : String(id);
}

/** What he is saying at his desk right now (the live_words event). Only ever shown. */
export type Spoken = { clientId: string; text: string; ts: number; until: number };

/** The spoken lines of one section after a live_words event. `now` is in ms. */
export function hearWords(have: Spoken[], event: HubEvent, section: string, now = Date.now()): Spoken[] {
  const { id, text, section: where, state, since, ttl_s: ttl } = event as Record<string, unknown>;
  if (typeof id !== "string" || where !== section) return have;
  const rest = have.filter((s) => s.clientId !== id);
  if (state === "gone" || typeof text !== "string" || !text) return rest;
  const until = now + (typeof ttl === "number" && ttl > 0 ? ttl : 6) * 1000;
  return [...rest, { clientId: id, text, ts: typeof since === "number" ? since : now / 1000, until }];
}

export function newClientId(now = Date.now(), random = Math.random()): string {
  return `web-${now.toString(36)}-${Math.floor(random * 0xffffff).toString(36)}`;
}

/** Puts a changed question block into the message that carries it. Unchanged when absent. */
export function patchQuestion(messages: Message[], messageId: number | undefined, question: Block): Message[] {
  const qid = question.id;
  let changed = false;
  const out = messages.map((m) => {
    if (messageId != null && m.id !== messageId) return m;
    const objects = blocksOf(m);
    if (!objects.some((o) => o.kind === "question" && o.id === qid)) return m;
    changed = true;
    return { ...m, meta: { ...m.meta, objects: objects.map((o) => (o.kind === "question" && o.id === qid ? question : o)) } };
  });
  return changed ? out : messages;
}

/** True when the panel of a section shows any of the modules an event names. */
export function panelTouched(panels: string[] | undefined, modules: unknown): boolean {
  if (!panels?.length || !Array.isArray(modules)) return false;
  return modules.some((m) => panels.includes(String(m)));
}
