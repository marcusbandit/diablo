import type { Hub } from "@diablo/hub";
import { useSyncExternalStore } from "react";
import { pieces, spokenText } from "./spoken";

/** One reply is read aloud at a time, whatever room it is in. */
let reading: number | null = null;
let run = 0;
let audio: HTMLAudioElement | null = null;
let finish: (() => void) | null = null;
const listeners = new Set<() => void>();

function set(id: number | null) {
  reading = id;
  for (const l of listeners) l();
}

export function useReading(): number | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => reading,
  );
}

/** Stops the reading, or only that of one message. */
export function stopReading(message?: number) {
  if (message != null && message !== reading) return;
  run++;
  audio?.pause();
  audio = null;
  finish?.();
  finish = null;
  if (reading !== null) set(null);
}

/** Reads a reply in his voice. Each piece is fetched while the one before it plays. */
export async function readAloud(hub: Hub, message: number, markdown: string, persona?: string): Promise<void> {
  stopReading();
  const mine = ++run;
  const parts = pieces(spokenText(markdown));
  if (!parts.length) return;
  set(message);
  const fetchPart = (i: number) => {
    const got = i < parts.length ? hub.speech(parts[i], { message, persona }) : null;
    got?.catch(() => {});
    return got;
  };
  try {
    let next = fetchPart(0);
    for (let i = 0; next; i++) {
      const blob = await next;
      if (mine !== run) return;
      next = fetchPart(i + 1);
      const url = URL.createObjectURL(blob);
      try {
        await play(url);
      } finally {
        URL.revokeObjectURL(url);
      }
      if (mine !== run) return;
    }
  } finally {
    if (mine === run) {
      audio = null;
      finish = null;
      set(null);
    }
  }
}

function play(url: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const player = new Audio(url);
    audio = player;
    finish = resolve;
    player.onended = () => resolve();
    player.onerror = () => reject(new Error("the voice could not be played"));
    player.play().catch(reject);
  });
}
