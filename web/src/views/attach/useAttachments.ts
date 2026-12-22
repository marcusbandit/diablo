import type { Hub } from "@diablo/hub";
import { useCallback, useSyncExternalStore } from "react";
import { errorText, useHub } from "../../lib/hub";
import { newClientId } from "../../lib/messages";
import { useToast } from "../../lib/toast";
import { keepLocal } from "./bytes";
import { fitting, type Attached } from "./files";

// Kept outside the view, so files wait in their room while he looks at another.
const trays = new Map<string, Attached[]>();
const listeners = new Set<() => void>();
const NONE: Attached[] = [];

function put(room: string, change: (have: Attached[]) => Attached[]): void {
  const next = change(trays.get(room) ?? NONE);
  if (next.length) trays.set(room, next);
  else trays.delete(room);
  for (const l of listeners) l();
}

const patch = (room: string, key: string, more: Partial<Attached>) =>
  put(room, (have) => have.map((f) => (f.key === key ? { ...f, ...more } : f)));

async function upload(hub: Hub, room: string, { key, file, name }: Attached): Promise<void> {
  patch(room, key, { state: "uploading", error: undefined });
  try {
    const sent = await hub.uploadFile(file, name);
    keepLocal(sent.id, file);
    patch(room, key, { state: "ready", sent });
  } catch (e) {
    patch(room, key, { state: "failed", error: errorText(e) });
  }
}

/** The files that wait in a room's composer. Each one uploads as he picks it. */
export function useAttachments(room: string) {
  const { hub } = useHub();
  const toast = useToast();
  const files = useSyncExternalStore(
    useCallback((l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    }, []),
    () => trays.get(room) ?? NONE,
  );

  const add = useCallback(
    (picked: Iterable<File>) => {
      const { files: fresh, problems } = fitting([...picked], (trays.get(room) ?? NONE).length);
      for (const p of problems) toast(p, "fail");
      const items = fresh.map((file): Attached => ({ key: newClientId(), name: file.name, file, state: "uploading" }));
      if (!items.length) return;
      put(room, (have) => [...have, ...items]);
      for (const item of items) upload(hub, room, item);
    },
    [hub, room, toast],
  );
  const retry = useCallback((item: Attached) => void upload(hub, room, item), [hub, room]);
  const remove = useCallback((key: string) => put(room, (have) => have.filter((f) => f.key !== key)), [room]);
  const clear = useCallback(() => put(room, () => NONE), [room]);

  return { files, ready: files.every((f) => f.state === "ready"), add, retry, remove, clear };
}
