import { useSyncExternalStore } from "react";

import { type Draft, Drafts } from "./drafts";
import { takenWhileAway } from "./pick";
import { draftsDisk } from "./platform";
import { engine } from "./useEngine";

export const drafts = new Drafts((name, type, bytes) => engine.upload(name, type, bytes), {
  keep: (name, from) => engine.keep(name, from),
  letGo: (local) => engine.letGo(local),
  upload: (local, name, type) => engine.uploadKept(local, name, type),
  uri: (local) => engine.kept(null, local),
  disk: draftsDisk,
});

engine.onForget = () => drafts.clear();

/** Brings back his unsent messages, and the picture he took while Android had closed the app. Once, at the root. */
export async function loadDrafts(): Promise<void> {
  const named = await drafts.load();
  const shot = await drafts.shotFor();
  if (shot) {
    const photo = takenWhileAway(shot.since);
    if (photo) drafts.attach(shot.section, [photo]);
    await drafts.shooting(null);
  }
  await engine.sweep(named);
}

/** What he has written and attached in a conversation but not sent. */
export function useDraft(section: string): Draft {
  const read = () => drafts.get(section);
  return useSyncExternalStore(drafts.subscribe, read, read);
}

export function useTyping(section: string): boolean {
  const read = () => drafts.get(section).text.length > 0;
  return useSyncExternalStore(drafts.subscribe, read, read);
}
