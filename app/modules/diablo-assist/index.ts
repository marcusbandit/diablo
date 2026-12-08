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

type Native = {
  configure(hubs: string[], token: string | null): void;
  status(): AssistStatus;
  openAssistantSettings(): void;
  openOverlaySettings(): void;
  setWake(on: boolean): void;
  resumeWake(): void;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloAssist") : null;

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
};
