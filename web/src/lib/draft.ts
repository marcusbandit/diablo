import type { Message } from "@diablo/hub";
import { readDraft, writeDraft } from "./theme";

/** What the box is for besides a new line: editing a message of his, replying to one, or changing a line
 * that still waits, which is named by its client id. */
export type Target = { kind: "edit" | "reply"; message: Message } | { kind: "queued"; message: Message; clientId: string; held: boolean };

/** Whether the box holds the words of an older line, and his draft stands aside. */
export const changes = (target: Target | null): boolean => target != null && target.kind !== "reply";

/** What is in the box of a room: the text, the message it is about, and what an edit pushed aside. */
export type Draft = { text: string; target: Target | null; aside: string };

const key = (section: string) => `diablo.target.${section}`;

export function loadDraft(section: string): Draft {
  const text = readDraft(section);
  try {
    const { target, text: edit } = JSON.parse(localStorage.getItem(key(section)) ?? "null") ?? {};
    const known = target?.kind === "edit" || target?.kind === "reply" || (target?.kind === "queued" && typeof target.clientId === "string");
    if (known && typeof target.message?.id === "number" && typeof target.message.text === "string") {
      return changes(target) ? { text: String(edit ?? ""), target, aside: text } : { text, target, aside: "" };
    }
  } catch {
    // blocked or broken: the text alone
  }
  return { text, target: null, aside: "" };
}

/** Keeps the line he was writing as the room's draft and an edit beside it, so neither is lost or sent as the other. */
export function saveDraft(section: string, { text, target, aside }: Draft): void {
  const editing = changes(target);
  writeDraft(section, editing ? aside : text);
  try {
    if (target) localStorage.setItem(key(section), JSON.stringify({ target, ...(editing ? { text } : {}) }));
    else localStorage.removeItem(key(section));
  } catch {
    // full or blocked: it still lives in the page
  }
}
