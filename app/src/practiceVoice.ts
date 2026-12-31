import { PermissionsAndroid, Platform } from "react-native";

import { assist } from "../modules/diablo-assist";
import type { Allowed, Asked, Ears, Hear, Listen } from "./practiceVoice.types";

export type { Allowed, Ears, Hear, Listen } from "./practiceVoice.types";

async function allowed(): Promise<Allowed> {
  if (Platform.OS !== "android" || !assist.talk.canDictate) return "none";
  if (assist.status().mic) return "yes";
  const answer = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
  return answer === "granted" ? "yes" : answer === "never_ask_again" ? "never" : "no";
}

function hear(on: Hear, asked?: Asked | null, waitMs?: number): Listen {
  let live = true;
  let begun = false;
  const stop = () => {
    live = false;
    talk.remove();
    done.remove();
  };
  const talk = assist.talk.watch((now) => {
    if (!live) return;
    if (!now.dictating) {
      if (!begun) return;
      stop();
      on.done("", null);
      return;
    }
    begun = true;
    on.heard(now.phase === "listening" ? "listening" : "thinking", now.heard);
  });
  const done = assist.talk.dictated((text, why, spoken) => {
    if (!live) return;
    stop();
    on.done(text, why, spoken);
  });
  assist.talk.dictate(true, asked ?? undefined, waitMs);
  return {
    finish: () => assist.talk.finish(),
    stop: () => {
      if (!live) return;
      stop();
      assist.talk.stopDictating();
    },
  };
}

const watchSaying = (fn: () => void) => {
  const sub = assist.aloud.watch(fn);
  return () => sub.remove();
};

export const ears: Ears = {
  can: { hear: assist.talk.canDictate, say: assist.available },
  say: (text, persona) => assist.aloud.say({ id: 0, text, persona, asked: Date.now() / 1000 }),
  replay: (text, persona) => assist.aloud.replay(text, persona),
  clip: (which, key, mora) => assist.aloud.clip(`/v1/coach/${which}/${encodeURIComponent(key)}${mora == null ? "" : `?mora=${mora}`}`),
  recording: (path) => assist.aloud.clip(path),
  hush: () => assist.aloud.stop(),
  saying: { subscribe: watchSaying, get: () => assist.aloud.now() !== "idle" },
  allowed,
  may: () => assist.status().mic,
  woken: () => true,
  hear,
  awake: (on) => assist.screen.keepOn(on),
};
