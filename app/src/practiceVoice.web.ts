import { Endpoint, QUIET_MS, WAIT_MS } from "./endpoint";
import { rms, resample, encodeWav, RATE } from "./wav";
import type { Allowed, Asked, Ears, Hear, Listen } from "./practiceVoice.types";
import { engine } from "./useEngine";
import { clipCache } from "./clips";
import type { Played } from "./replay";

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
let coming: { text: string; persona: string | null } | null = null;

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

const stopSound = () => end("stopped");
const hush = () => {
  coming = null;
  stopSound();
};
const reached = (text: string) => {
  if (coming?.text === text) coming = null;
};

function say(text: string, persona: string | null): Promise<Played> {
  return play(() => clipOf(text, persona), text);
}

/** Plays a wav once it is loaded, in place of whatever plays now. text is the line it says, when it is one the coach is to say. */
function play(load: () => Promise<ArrayBuffer | null>, text = ""): Promise<Played> {
  stopSound();
  const mine = turn;
  const played = new Promise<Played>((done) => (over = done));
  const ended = (how: Played) => () => void (mine === turn && end(how));
  set(true);
  void load().then((wav) => {
    if (mine !== turn) return;
    if (text) reached(text);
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

async function replay(text: string, persona: string | null): Promise<Played> {
  const how = await say(text, persona);
  if (how !== "stopped" && coming) await say(coming.text, coming.persona);
  return how;
}

export const ears: Ears = {
  can: { hear: typeof AudioContext !== "undefined", say: typeof Audio !== "undefined" },
  say: (text, persona) => {
    coming = { text, persona };
    void say(text, persona);
  },
  replay,
  clip: (which, key, mora) => play(() => engine.practiceClip(which, key, mora)),
  recording: (path) => play(() => engine.recording(path)),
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
  awake: () => undefined,
};
