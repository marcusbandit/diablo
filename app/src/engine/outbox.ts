import type { Outgoing, Store } from "./store";
import type { ChatReply, Message } from "./wire";

/** What a failed send means for the line: it waits, it failed for good, or the hub forgot us. */
export type Verdict = "wait" | "fail" | "unpaired";

/**
 * 0 is no answer at all, 409 the same line still running on the hub, 429 too many at once, 502
 * and 504 a proxy in front of a hub that is restarting, 503 a standby that takes no turns: the
 * line waits, and the client id makes sending it again safe. 401 and 403 mean the hub no longer
 * knows this device. Anything else the hub refused for good, and so is a 502 from the hub itself
 * saying its agent failed: it kept nothing of the line, and sending it again runs the turn again.
 */
export function verdict(status: number, detail = ""): Verdict {
  if (status === 502 && detail.startsWith("the agent failed")) return "fail";
  if (status === 0 || status === 409 || status === 429 || status === 502 || status === 503 || status === 504) return "wait";
  if (status === 401 || status === 403) return "unpaired";
  return "fail";
}

/** The two messages a turn stored on the hub, as the store keeps them, so they show at once. */
export function turnMessages(line: Outgoing, reply: ChatReply, now = Date.now() / 1000): Message[] {
  const out: Message[] = [];
  const meta = { section: line.section, client_id: line.clientId };
  const mine = { ...meta, ...(line.files ? { attachments: line.files.map(({ local: _, ...f }) => f) } : {}), ...(line.reply ? { reply_to: line.reply } : {}) };
  if (reply.user_id > 0) out.push({ id: reply.user_id, role: "user", text: line.text, ts: line.created, meta: mine });
  if (reply.id > 0) out.push({ id: reply.id, role: "assistant", text: reply.reply, ts: now, ...(reply.persona ? { persona: reply.persona } : {}), meta: { ...meta, objects: reply.objects } });
  return out;
}

const status = (error: unknown) => {
  const s = (error as { status?: unknown } | null)?.status;
  return typeof s === "number" ? s : 0;
};

/** What an error from the hub means for the line it stopped, and its words. */
export function judge(error: unknown): { means: Verdict; why: string } {
  const why = error instanceof Error ? error.message : String(error);
  return { means: verdict(status(error), why), why };
}

/**
 * Sends the outbox in the order he wrote it, one line at a time: the next goes once the hub has the
 * one before. `post` takes a line out of the queue, as taken or as failed. A line that could not get
 * through stops the run, and it and everything after it wait for the next one. A line `hold` names
 * waits alone.
 */
export async function flush(store: Store, post: (line: Outgoing) => Promise<"taken" | Verdict>, hold: (line: Outgoing) => boolean): Promise<"empty" | "wait" | "unpaired"> {
  for (;;) {
    const line = store.outbox.find((l) => l.state === "queued" && !hold(l));
    if (!line) return "empty";
    const out = await post(line);
    if (out === "wait" || out === "unpaired") return out;
  }
}
