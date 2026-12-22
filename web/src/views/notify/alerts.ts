import type { Message } from "@diablo/hub";
import { excerpt } from "../../lib/find";
import { blocksOf } from "../../lib/messages";
import { fill, WORDS } from "../../lib/words";

const W = WORDS.notifications;

export type Alert = { id: number; section: string; title: string; body: string };

/** Lines answered where he asked: aloud, in Telegram, on the phone, or in the desktop app with its own toast. */
const ELSEWHERE = new Set(["voice", "telegram", "phone", "desktop"]);

/** What a new message says to someone who is not looking, or null when it is nothing to call him for. */
export function alertFor(message: Message, section: string): Alert | null {
  if (message.role !== "assistant" || ELSEWHERE.has(message.source ?? "")) return null;
  const who = message.meta?.persona === "milim" ? "Milim" : "Diablo";
  const asks = blocksOf(message).find((b) => b.kind === "question" && (b.state == null || b.state === "pending"));
  const scheduled = message.meta?.kind === "scheduled" || message.source === "schedule";
  const title = asks ? fill(W.question, { who }) : scheduled ? W.scheduled : message.source === "web" ? fill(W.reply, { who }) : "";
  if (!title) return null;
  const words = message.text || (asks && typeof asks.question === "string" ? asks.question : "");
  return { id: message.id, section, title, body: excerpt(words, [], 160) };
}

/** Where a room's "New" line goes: before the first line of someone else's past what he has read. */
export function firstNew(messages: Pick<Message, "id" | "role">[], readTo: number | null): number | null {
  if (readTo == null) return null;
  return messages.find((m) => m.id > readTo && m.role !== "user")?.id ?? null;
}
