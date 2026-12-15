import { MAIN } from "./engine/engine";
import type { BusyTurn } from "./engine/wire";
import { S } from "./strings";

/** A turn the engine follows in one section, as far as the live line needs it. */
export type LiveTurn = { state: string; step: string; tool: string; since: number };

/** The hub's conversation behind a section: the main one, or `sec-<id>`. */
export const convOf = (section: string) => (section === MAIN ? "main" : `sec-${section}`);

const SSH_ARGS = new Set(["-o", "-i", "-p", "-l", "-F", "-J", "-L", "-R", "-D", "-E", "-b", "-c", "-m", "-S", "-W", "-w"]);
const LAUNCH = new Set(["t3_thread_launch", "create_threads", "delegate_task", "t3_thread_send"]);
const WORDS: Record<string, string> = {
  WebSearch: "searching the web",
  WebFetch: "reading the web",
  Read: "reading files",
  Glob: "looking through files",
  Grep: "searching files",
  Write: "writing files",
  Edit: "editing files",
  Task: "asking a helper",
  Agent: "asking a helper",
  ToolSearch: "finding a tool",
  hue_light: "the lights",
  lights: "the lights",
  notify: "messaging you",
  save_fact: "remembering",
  recall_facts: "remembering",
  forget_fact: "forgetting",
  confirm_fact: "remembering",
  add_reminder: "setting a reminder",
  list_reminders: "checking reminders",
  cancel_reminder: "cancelling a reminder",
  update_reminder: "changing a reminder",
  watch_t3_thread: "watching T3",
  update_task: "updating a task",
  emit_object: "making a card",
  ask_user: "asking you",
  send_voice: "speaking",
  brain_search: "searching the vault",
  brain_read: "reading the vault",
  brain_log: "writing the vault",
  Bash: "running a command",
  run_shell: "running a command",
};

/**
 * A tool step's label (`name on host: detail`) in a few plain words, the same way the hub's
 * busy feed says it (hub/busy.py words), for steps that only came as a `turn` event.
 */
export function stepWords(label: string): string {
  const [head, ...rest] = String(label ?? "").split(": ");
  const detail = rest.join(": ");
  const [rawName, host = ""] = head.split(" on ");
  const name = rawName.trim();
  if (!name) return "";
  if (LAUNCH.has(name)) return host ? `launching on ${host}` : "launching on T3";
  if (name.startsWith("t3_")) return host ? `T3 on ${host}` : "checking T3";
  if (name.includes("mail") || name.includes("jorbis")) return "checking mail";
  if ((name === "Bash" || name === "run_shell") && detail.trim().startsWith("ssh ")) {
    const words = detail.trim().split(/\s+/).slice(1);
    for (let k = 0; k < words.length; k++) {
      if (SSH_ARGS.has(words[k])) k++;
      else if (!words[k].startsWith("-")) return `on ${words[k].split("@").pop()}`;
    }
  }
  return WORDS[name] ?? name.replace(/_/g, " ");
}

/** "40 s", "4 min", "2 h": how long something has run, or "" under a second. */
export function elapsed(seconds: number): string {
  const s = Math.floor(Math.max(0, seconds));
  if (s < 1) return "";
  if (s < 60) return S.live.seconds(s);
  if (s < 3600) return S.live.minutes(Math.floor(s / 60));
  return S.live.hours(Math.floor(s / 3600));
}

const cap = (text: string) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : text);

/** The busy turns that belong to a section, or every one when no section is named. */
function busyFor(busy: BusyTurn[], section?: string): BusyTurn[] {
  if (!section) return busy;
  const conv = convOf(section);
  return busy.filter((b) => b.conv === conv);
}

/**
 * When the turn running in a section started, or null when none runs there. A turn the hub
 * reports and the engine's own wait for a line both count; the older one is the turn in front.
 */
export function turnSince(busy: BusyTurn[], turns: Record<string, LiveTurn>, section: string): number | null {
  const times = busyFor(busy, section).map((b) => b.since);
  const own = turns[section];
  if (own) times.push(own.since);
  return times.length ? Math.min(...times) : null;
}

/**
 * One line saying what he is doing right now and for how long, like "Checking mail · 40 s", or
 * null while he is not working. With a section it speaks for the turn there first; without one,
 * for whatever he is doing anywhere, newest first. The hub's own words win; a step the engine
 * heard on the event stream fills in while the hub still only says he is thinking.
 */
export function liveLine(busy: BusyTurn[], turns: Record<string, LiveTurn>, now: number, section?: string): string | null {
  const newest = <T extends { since: number }>(list: T[]): T | null => (list.length ? list.reduce((a, b) => (b.since > a.since ? b : a)) : null);
  let hub = newest(busyFor(busy, section));
  let own: LiveTurn | null = section ? (turns[section] ?? null) : newest(Object.values(turns));
  if (section && !hub && !own) {
    hub = newest(busy);
    own = newest(Object.values(turns));
  }
  if (!hub && !own) return null;
  const heard = own ? own.tool || (own.step ? stepWords(own.step) : "") : "";
  const said = hub?.words && hub.words !== S.live.thinking ? hub.words : hub?.step ? stepWords(hub.step) : "";
  const what = cap(said || heard || S.live.thinking);
  const took = elapsed(now - (hub ? hub.since : own!.since));
  return took ? `${what}${S.live.sep}${took}` : what;
}

/** A line as the receipt needs it. */
export type ReceiptLine = { key: string; role: string; state: string; ts: number };

/**
 * The line that gets "Got it, after this step.": his newest line, once the hub has it and
 * while a turn that started before it still runs. A line that started its own turn gets none.
 */
export function receiptFor(lines: ReceiptLine[], since: number | null): string | null {
  if (since == null) return null;
  for (let i = lines.length - 1; i >= 0; i--) {
    const l = lines[i];
    if (l.role === "assistant") return null;
    if (l.role === "user" && l.state === "sent") return l.ts > since + 0.5 ? l.key : null;
  }
  return null;
}

/** The tool steps that made a reply, as one quiet line: "Checking mail, the lights". */
export function stepsLine(meta: Record<string, unknown> | null): string | null {
  const steps = meta?.steps;
  if (!Array.isArray(steps) || !steps.length) return null;
  const words: string[] = [];
  for (const s of steps) {
    const label = typeof s === "string" ? s : typeof s?.step === "string" ? s.step : typeof s?.tool === "string" ? s.tool : "";
    const w = stepWords(label);
    if (w && words[words.length - 1] !== w && !words.includes(w)) words.push(w);
  }
  return words.length ? cap(words.join(", ")) : null;
}
