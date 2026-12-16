import { Endpoint, QUIET_MS, WAIT_MS } from "./endpoint";
import { rms, resample, encodeWav, RATE } from "./wav";
import type { Allowed, Asked, Ears, Hear, Listen } from "./practiceVoice.types";
import { engine } from "./useEngine";

export type { Allowed, Ears, Hear, Listen } from "./practiceVoice.types";

const media = () => (typeof navigator === "undefined" ? undefined : navigator.mediaDevices);

let granted: boolean | null = null;

async function allowed(): Promise<Allowed> {
  if (typeof window === "undefined" || typeof AudioContext === "undefined") return "none";
  if (!media()?.getUserMedia) return window.isSecureContext ? "none" : "insecure";
  try {
    (await media()!.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
    granted = true;
    return "yes";
  } catch (error) {
    granted = false;
    return (error as { name?: string })?.name === "NotFoundError" ? "none" : "no";
  }
}

function hear(on: Hear, _asked?: Asked | null, waitMs = WAIT_MS): Listen {
  let live = true;
  let sendNow = () => undefined;
  let cancelNow = () => undefined;
  void (async () => {
    let stream: MediaStream;
    try {
      stream = await media()!.getUserMedia({ audio: true });
    } catch {
      if (live) on.done("", "The microphone is not available.");
      return;
    }
    if (!live) return stream.getTracks().forEach((t) => t.stop());
    const context = new AudioContext();
    void context.resume();
    const source = context.createMediaStreamSource(stream);
    const tap = context.createScriptProcessor(4096, 1, 1);
    const pieces: Float32Array[] = [];
    const end = new Endpoint(QUIET_MS, waitMs);
    let sent = false;
    const send = async (cancelled: boolean, unheard: boolean) => {
      if (sent) return;
      sent = true;
      tap.disconnect();
      source.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      void context.close();
      if (!live) return;
      if (cancelled) return void on.done("", null);
      if (unheard || !end.spoke) return void on.done("", null);
      on.heard("thinking", "");
      const text = await engine.transcribe(encodeWav(pieces));
      if (live) on.done(text ?? "", text == null ? "I could not make that out." : null);
    };
    sendNow = () => void send(false, false);
    cancelNow = () => void send(true, false);
    tap.onaudioprocess = (e) => {
      if (sent) return;
      const frame = resample(new Float32Array(e.inputBuffer.getChannelData(0)), context.sampleRate);
      pieces.push(frame);
      const step = end.frame(rms(frame), (frame.length / RATE) * 1000);
      if (step === "unheard") void send(false, true);
      else if (step === "done") void send(false, false);
    };
    source.connect(tap);
    tap.connect(context.destination);
    on.heard("listening", "");
  })();
  return {
    finish: () => sendNow(),
    stop: () => {
      if (!live) return;
      live = false;
      cancelNow();
    },
  };
}

let audio: HTMLAudioElement | null = null;
let url: string | null = null;
const listeners = new Set<() => void>();
let playing = false;
const set = (on: boolean) => {
  if (on === playing) return;
  playing = on;
  listeners.forEach((fn) => fn());
};
let turn = 0;

const hush = () => {
  turn++;
  if (audio) {
    audio.pause();
    audio.src = "";
    audio = null;
  }
  if (url) URL.revokeObjectURL(url);
  url = null;
  set(false);
};

async function say(text: string, persona: string | null) {
  hush();
  const mine = turn;
  set(true);
  const wav = await engine.speech(text, persona);
  if (mine !== turn) return;
  if (!wav) return set(false);
  url = URL.createObjectURL(new Blob([wav], { type: "audio/wav" }));
  const next = new Audio(url);
  audio = next;
  next.onended = () => mine === turn && hush();
  next.onerror = () => mine === turn && hush();
  void next.play().catch(() => mine === turn && hush());
}

export const ears: Ears = {
  can: { hear: typeof AudioContext !== "undefined", say: typeof Audio !== "undefined" },
  say: (text, persona) => void say(text, persona),
  hush,
  saying: {
    subscribe: (fn) => {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
    get: () => playing,
  },
  allowed,
  may: () => granted,
  woken: () => navigator.userActivation?.hasBeenActive !== false,
  hear,
};
