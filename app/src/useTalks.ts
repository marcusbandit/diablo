import { useCallback, useEffect, useSyncExternalStore } from "react";

import type { TalkHead } from "./engine/talks";
import type { Talk } from "./engine/wire";
import { engine } from "./useEngine";

export const useTalkHeads = (): TalkHead[] => useSyncExternalStore(engine.talks.subscribe, engine.talks.heads, engine.talks.heads);

export function useTalk(id: string): Talk | null {
  const read = useCallback(() => engine.talks.one(id), [id]);
  useEffect(() => engine.talks.follow(id), [id]);
  return useSyncExternalStore(engine.talks.subscribe, read, read);
}
