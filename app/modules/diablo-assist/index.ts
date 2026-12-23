import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo";

/** Where the phone stands with what the assistant needs. */
export type AssistStatus = {
  /** Diablo holds Android's assistant role: holding power opens him. */
  assistant: boolean;
  /** He may draw over other apps. */
  overlay: boolean;
  /** He may use the microphone. */
  mic: boolean;
  /** He listens for his names, Diablo and Milim, even with the screen off. */
  wake: boolean;
  /** He was turned on or off by hand at least once. */
  wakeChosen: boolean;
  /** What those ears are doing now: listening, paused while he talks, no_models, no_mic, blocked, off. */
  hearing: string;
};

/** The voice conversation the phone holds with him, as the native side reports it. */
export type TalkNow = { phase: "resting" | "listening" | "thinking" | "speaking" | "trouble"; heard: string; reply: string; asks: boolean; queued?: boolean; dictating?: boolean };

/** What reading replies aloud is doing: nothing, waiting for a reply or its voice, or speaking. */
export type AloudPhase = "idle" | "waiting" | "speaking";

/** The practice question a dictated line answers, and the language the hub expects it in, when the hub says. */
type Asked = { id: string; hear?: string };
type Dictated = { text: string; why?: string | null; by?: string | null; ended?: number | null; wordsMs?: number | null };
type SpokenBy = { by: string; ended: number; wordsMs: number };

type Native = {
  talkNow(): TalkNow;
  talkHear(): Promise<void>;
  talkDictate?(patient: boolean, item: string | null, hear: string | null, waitMs: number | null): Promise<void>;
  talkStopDictating?(): Promise<void>;
  talkFinish(): Promise<void>;
  talkStopSpeaking(): Promise<void>;
  talkQuiet(): Promise<void>;
  talkAloud?(): boolean;
  talkSetAloud?(on: boolean): void;
  talkLevel(): number;
  addListener(event: "onTalk", fn: (now: TalkNow) => void): { remove(): void };
  addListener(event: "onDictated", fn: (out: Dictated) => void): { remove(): void };
  addListener(event: "onAloud", fn: (now: { phase: AloudPhase }) => void): { remove(): void };
  addListener(event: "onAloudTick", fn: () => void): { remove(): void };
  screenKeepOn?(on: boolean): void;
  routeSpeaker?(): boolean;
  routeSetSpeaker?(on: boolean): void;
  aloudNow?(): AloudPhase;
  aloudWaiting?(on: boolean): Promise<void>;
  aloudSay?(id: number, text: string, persona: string | null, asked: number): Promise<void>;
  aloudReplay?(text: string, persona: string | null): Promise<"played" | "stopped" | "failed">;
  aloudClip?(path: string): Promise<"played" | "stopped" | "failed">;
  aloudStop?(): Promise<void>;
  aloudOff?(): Promise<void>;
  configure(hubs: string[], token: string | null): void;
  status(): AssistStatus;
  openAssistantSettings(): void;
  openOverlaySettings(): void;
  setWake(on: boolean): void;
  resumeWake(): void;
  setWhere(section: string | null, parts: string[]): void;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloAssist") : null;

const RESTING: TalkNow = { phase: "resting", heard: "", reply: "", asks: false };

const NONE: AssistStatus = { assistant: false, overlay: false, mic: false, wake: false, wakeChosen: false, hearing: "off" };

/** The phone's assistant side (modules/diablo-assist). Everything is a no-op off Android. */
export const assist = {
  available: native != null,
  /** Hands the hubs and this device's token to the assistant, which talks to the hub on its own. */
  configure: (hubs: string[], token: string | null) => native?.configure(hubs, token),
  status: (): AssistStatus => native?.status() ?? NONE,
  openAssistantSettings: () => native?.openAssistantSettings(),
  openOverlaySettings: () => native?.openOverlaySettings(),
  setWake: (on: boolean) => native?.setWake(on),
  resumeWake: () => native?.resumeWake(),
  /** The section and place in the app his voice there belongs to; null while the app is away. */
  setWhere: (section: string | null, parts: string[]) => native?.setWhere?.(section, parts),
  /** Voice in the app: listen for one line, which goes to the hub and comes back spoken in his voice. */
  talk: {
    now: (): TalkNow => native?.talkNow() ?? RESTING,
    hear: () => void native?.talkHear().catch(() => undefined),
    finish: () => void native?.talkFinish().catch(() => undefined),
    stopSpeaking: () => void native?.talkStopSpeaking().catch(() => undefined),
    quiet: () => void native?.talkQuiet().catch(() => undefined),
    /** Whether his replies here are said, or only shown. Kept on the device by the native side, also while the app is closed. */
    aloud: (): boolean => native?.talkAloud?.() ?? true,
    setTalkAloud: (on: boolean) => native?.talkSetAloud?.(on),
    level: (): number => native?.talkLevel() ?? 0,
    watch: (fn: (now: TalkNow) => void) => native?.addListener("onTalk", fn) ?? { remove() {} },
    /** Dictation for a text field: one line heard, its words handed back, nothing sent to him. */
    canDictate: native?.talkDictate != null,
    dictate: (patient = false, answers?: Asked, waitMs?: number) => void native?.talkDictate?.(patient, answers?.id ?? null, answers?.hear ?? null, waitMs ?? null).catch(() => undefined),
    stopDictating: () => void native?.talkStopDictating?.().catch(() => undefined),
    dictated: (fn: (text: string, why: string | null, spoken: SpokenBy | null) => void) =>
      native?.addListener("onDictated", (out) => fn(out.text, out.why ?? null, out.by && out.ended != null ? { by: out.by, ended: out.ended, wordsMs: out.wordsMs ?? 0 } : null)) ?? { remove() {} },
  },
  /** Where his voice comes out of the phone: the loudspeaker or the earpiece. Kept on the device by the native side. */
  route: {
    /** On: the loudspeaker, which is how it starts. Off: the earpiece. Headphones win over both. */
    speaker: (): boolean => native?.routeSpeaker?.() ?? true,
    /** Takes effect at once, also on a reply being said now. */
    setSpeaker: (on: boolean) => native?.routeSetSpeaker?.(on),
  },
  /** The app's own screen. */
  screen: {
    /** Holds the screen on while the app is in front, for a session that runs by voice with the phone in a pocket. */
    keepOn: (on: boolean) => native?.screenKeepOn?.(on),
  },
  /** Replies to lines sent from the app itself, read out loud through the phone's media output. */
  aloud: {
    now: (): AloudPhase => native?.aloudNow?.() ?? "idle",
    /** A line is on its way and its reply will be read, or none is any more. Keeps the app awake meanwhile. */
    waiting: (on: boolean) => void native?.aloudWaiting?.(on).catch(() => undefined),
    say: (reply: { id: number; text: string; persona: string | null; asked: number }) => void native?.aloudSay?.(reply.id, reply.text, reply.persona, reply.asked).catch(() => undefined),
    replay: (text: string, persona: string | null): Promise<"played" | "stopped" | "failed"> => native?.aloudReplay?.(text, persona).catch(() => "failed" as const) ?? Promise.resolve("failed" as const),
    /** Plays a wav the hub serves at path, such as a practice recording, in the place of what is read now. */
    clip: (path: string): Promise<"played" | "stopped" | "failed"> => native?.aloudClip?.(path).catch(() => "failed" as const) ?? Promise.resolve("failed" as const),
    stop: () => void native?.aloudStop?.().catch(() => undefined),
    /** Stops, and reads nothing more until a line is on its way again. */
    off: () => void native?.aloudOff?.().catch(() => undefined),
    watch: (fn: (phase: AloudPhase) => void) => native?.addListener("onAloud", (now) => fn(now.phase)) ?? { remove() {} },
    /** Every few seconds while a line is on its way, also with the screen off, when the app's own timers stand still. */
    onTick: (fn: () => void) => native?.addListener("onAloudTick", fn) ?? { remove() {} },
  },
};
