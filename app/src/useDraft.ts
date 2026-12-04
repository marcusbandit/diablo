import { useSyncExternalStore } from "react";

import { type Draft, Drafts } from "./drafts";
import { engine } from "./useEngine";

export const drafts = new Drafts((name, type, bytes) => engine.upload(name, type, bytes));

/** What he has written and attached in a conversation but not sent. */
export function useDraft(section: string): Draft {
  const read = () => drafts.get(section);
  return useSyncExternalStore(drafts.subscribe, read, read);
}
