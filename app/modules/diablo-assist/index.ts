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

type Native = {
  talkNow(): TalkNow;
  talkHear(): Promise<void>;
  talkDictate?(): Promise<void>;
  talkStopDictating?(): Promise<void>;
  talkFinish(): Promise<void>;
  talkStopSpeaking(): Promise<void>;
  talkQuiet(): Promise<void>;
  talkLevel(): number;
  addListener(event: "onTalk", fn: (now: TalkNow) => void): { remove(): void };
  addListener(event: "onDictated", fn: (out: { text: string; why?: string | null }) => void): { remove(): void };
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
    level: (): number => native?.talkLevel() ?? 0,
    watch: (fn: (now: TalkNow) => void) => native?.addListener("onTalk", fn) ?? { remove() {} },
    /** Dictation for a text field: one line heard, its words handed back, nothing sent to him. */
    canDictate: native?.talkDictate != null,
    dictate: () => void native?.talkDictate?.().catch(() => undefined),
    stopDictating: () => void native?.talkStopDictating?.().catch(() => undefined),
    dictated: (fn: (text: string, why: string | null) => void) => native?.addListener("onDictated", (out) => fn(out.text, out.why ?? null)) ?? { remove() {} },
  },
};
