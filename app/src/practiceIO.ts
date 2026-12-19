/** How he takes part in a practice session from this device: whether the coach is heard and whether he answers aloud. */

export type Io = { listening: boolean; speaking: boolean; handsFree: boolean };
export type IoKey = keyof Io;

/** Listening and Speaking start off; Hands free starts on, since an answer said aloud should not wait for a tap. */
export const IO_OFF: Io = { listening: false, speaking: false, handsFree: true };

/** The toggles as they were kept, or both off when nothing usable was. */
export function readIo(raw: string | null | undefined): Io {
  try {
    const x = raw ? (JSON.parse(raw) as Record<string, unknown>) : null;
    return { listening: x?.listening === true, speaking: x?.speaking === true, handsFree: x?.handsFree !== false };
  } catch {
    return IO_OFF;
  }
}

export const writeIo = (io: Io) => JSON.stringify(io);

export const toggled = (io: Io, key: IoKey): Io => ({ ...io, [key]: !io[key] });

/** What this device can do at all: play the coach, and hear him. */
export type Can = { hear: boolean; say: boolean };

/** What the toggles amount to here: a toggle for a thing the device cannot do is off, whatever was kept. */
export const effective = (io: Io, can: Can): Io => ({ listening: io.listening && can.say, speaking: io.speaking && can.hear, handsFree: io.handsFree });

/** How long a spoken answer waits, written out for him to see, before it is sent on its own. A tap on it takes it back. */
export const GRACE_MS = 1500;

/** The words the coach says for a reply, or null when nothing is to be said. */
export function toSay(io: Io, can: Can, reply: string): string | null {
  const text = reply.replace(/\s+/g, " ").trim();
  return effective(io, can).listening && text ? text : null;
}

export type Mic =
  | { phase: "off" }
  | { phase: "ready" }
  | { phase: "asking" }
  | { phase: "listening"; heard: string }
  | { phase: "thinking"; heard: string }
  | { phase: "refused"; always: boolean }
  | { phase: "unavailable"; why: "device" | "browser" };

export type MicEvent =
  | { kind: "speaking"; on: boolean }
  | { kind: "tap" }
  | { kind: "permission"; answer: "yes" | "no" | "never" | "none" | "insecure" }
  | { kind: "heard"; phase: "listening" | "thinking"; text: string }
  | { kind: "finished" }
  | { kind: "stop" };

export const MIC_OFF: Mic = { phase: "off" };

/** The microphone's state after something happens. A tap while he talks sends what was said so far; a tap on a refusal asks again. */
export function mic(now: Mic, event: MicEvent): Mic {
  switch (event.kind) {
    case "speaking":
      return event.on ? (now.phase === "off" ? { phase: "ready" } : now) : MIC_OFF;
    case "tap":
      if (now.phase === "ready" || now.phase === "refused") return { phase: "asking" };
      if (now.phase === "listening") return { phase: "thinking", heard: now.heard };
      return now;
    case "permission":
      if (now.phase !== "asking") return now;
      if (event.answer === "yes") return { phase: "listening", heard: "" };
      if (event.answer === "none") return { phase: "unavailable", why: "device" };
      if (event.answer === "insecure") return { phase: "unavailable", why: "browser" };
      return { phase: "refused", always: event.answer === "never" };
    case "heard":
      return now.phase === "listening" || now.phase === "thinking" ? { phase: event.phase, heard: event.text || now.heard } : now;
    case "finished":
    case "stop":
      return now.phase === "off" || now.phase === "unavailable" ? now : { phase: "ready" };
  }
}

/** Whether the microphone is open or about to be. */
export const hearing = (m: Mic) => m.phase === "asking" || m.phase === "listening" || m.phase === "thinking";

/** Whether the page can start listening: the coach has to be quiet, or its own voice would be taken for his answer. */
export const mayListen = (m: Mic, coachSpeaking: boolean) => (m.phase === "ready" || m.phase === "refused") && !coachSpeaking;
