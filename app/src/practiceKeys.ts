/** The browser's keys in the practice room: Enter answers, H asks for a hint, Space held down holds the microphone open. */

export type MicPhase = string;
/** What a key does: send the draft, go to the field, ask for a hint, open the microphone, or close it on release. cancel drops
 * a microphone still being opened; finish ends one that is listening, so what was heard is sent. still only keeps the key from
 * the page. */
export type KeyAct = "submit" | "field" | "hint" | "open" | "still" | "cancel" | "finish" | null;
/** The element a key was pressed on, as much of it as decides whether the key is its own. */
export type KeyTarget = { tag: string; role: string | null; editable: boolean } | null;
export type KeyPress = { key: string; repeat: boolean; mod: boolean; target: KeyTarget };

const FIELDS = new Set(["INPUT", "TEXTAREA", "SELECT"]);
const CONTROLS = new Set(["BUTTON", "A"]);
const ROLES = new Set(["button", "switch", "checkbox", "link", "tab", "menuitem", "radio"]);

/** Whether the key belongs to what has focus: a field takes every key, a button or switch takes Enter and Space. */
export function ownsKey(t: KeyTarget, key: string): boolean {
  if (!t) return false;
  if (t.editable || FIELDS.has(t.tag)) return true;
  return (key === "Enter" || key === " ") && (CONTROLS.has(t.tag) || (t.role != null && ROLES.has(t.role)));
}

/** A key going down. A held key repeating does nothing: one hint, one answer, one microphone per press. */
export function keyDown(e: KeyPress, now: { draft: string; phase: MicPhase }): KeyAct {
  if (e.mod || ownsKey(e.target, e.key)) return null;
  // Space is always this room's while it is on, so the page never scrolls under it; it opens only a microphone that is ready.
  if (e.key === " ") return !e.repeat && (now.phase === "ready" || now.phase === "refused") ? "open" : "still";
  if (e.repeat) return null;
  if (e.key === "Enter") return now.draft.trim() ? "submit" : "field";
  if (e.key === "h" || e.key === "H") return "hint";
  return null;
}

/** Space let go after it opened the microphone: a microphone still opening is dropped, one listening sends what it heard. */
export function spaceUp(phase: MicPhase): KeyAct {
  if (phase === "listening") return "finish";
  if (phase === "asking") return "cancel";
  return null;
}

/** The parts of an element that decide the key, read from the DOM. */
export function targetOf(el: EventTarget | null): KeyTarget {
  const x = el as { tagName?: string; isContentEditable?: boolean; getAttribute?: (name: string) => string | null } | null;
  if (!x || typeof x.tagName !== "string") return null;
  return { tag: x.tagName.toUpperCase(), role: x.getAttribute?.("role") ?? null, editable: !!x.isContentEditable };
}
