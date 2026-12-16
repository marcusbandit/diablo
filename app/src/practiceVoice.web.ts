import { Endpoint } from "./endpoint";
import { rms, resample, encodeWav, RATE } from "./wav";
import type { Allowed, Ears, Hear, Listen } from "./practiceVoice.types";
import { engine } from "./useEngine";
import { clipCache } from "./clips";
import type { Played } from "./replay";

export type { Allowed, Ears, Hear, Listen } from "./practiceVoice.types";

const media = () => (typeof navigator === "undefined" ? undefined : navigator.mediaDevices);

async function allowed(): Promise<Allowed> {
  if (typeof window === "undefined" || typeof AudioContext === "undefined") return "none";
  if (!media()?.getUserMedia) return window.isSecureContext ? "none" : "insecure";
  try {
    (await media()!.getUserMedia({ audio: true })).getTracks().forEach((t) => t.stop());
    return "yes";
  } catch (error) {
    return (error as { name?: string })?.name === "NotFoundError" ? "none" : "no";
  }
}

function hear(on: Hear): Listen {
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
    const source = context.createMediaStreamSource(stream);
    const tap = context.createScriptProcessor(4096, 1, 1);
    const pieces: Float32Array[] = [];
    const end = new Endpoint();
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
let over: ((how: Played) => void) | null = null;
const listeners = new Set<() => void>();
let playing = false;
const set = (on: boolean) => {
  if (on === playing) return;
  playing = on;
  listeners.forEach((fn) => fn());
};
let turn = 0;
const clipOf = clipCache((text, persona) => engine.speech(text, persona));

const end = (how: Played) => {
  const done = over;
  over = null;
  turn++;
  if (audio) {
    audio.pause();
    audio.src = "";
    audio = null;
  }
  if (url) URL.revokeObjectURL(url);
  url = null;
  set(false);
  done?.(how);
};

const hush = () => end("stopped");

function say(text: string, persona: string | null): Promise<Played> {
  hush();
  const mine = turn;
  const played = new Promise<Played>((done) => (over = done));
  const ended = (how: Played) => () => void (mine === turn && end(how));
  set(true);
  void clipOf(text, persona).then((wav) => {
    if (mine !== turn) return;
    if (!wav) return end("failed");
    url = URL.createObjectURL(new Blob([wav], { type: "audio/wav" }));
    const next = new Audio(url);
    audio = next;
    next.onended = ended("played");
    next.onerror = ended("failed");
    void next.play().catch(ended("failed"));
  });
  return played;
}

export const ears: Ears = {
  can: { hear: typeof AudioContext !== "undefined", say: typeof Audio !== "undefined" },
  say: (text, persona) => void say(text, persona),
  replay: say,
  hush,
  saying: {
    subscribe: (fn) => {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
    get: () => playing,
  },
  allowed,
  hear,
};
