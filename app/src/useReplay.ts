import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { ears } from "./practiceVoice";
import { replayer } from "./replay";

const FAILED_MS = 4000;

export function useReplay(mic: { pause: () => boolean; reopen: () => void }) {
  const latest = useRef(mic);
  latest.current = mic;
  const [replay] = useState(() => replayer({ play: ears.replay, hush: ears.hush, pauseMic: () => latest.current.pause(), openMic: () => latest.current.reopen() }));
  const now = useSyncExternalStore(replay.subscribe, replay.get, replay.get);

  useEffect(() => {
    if (!now.failed) return;
    const timer = setTimeout(replay.drop, FAILED_MS);
    return () => clearTimeout(timer);
  }, [now, replay]);

  useEffect(
    () => () => {
      const { key, failed } = replay.get();
      replay.drop();
      if (key && !failed) ears.hush();
    },
    [replay],
  );

  return { ...now, tap: replay.tap, sound: replay.sound, take: replay.take, shut: replay.shut, drop: replay.drop };
}
