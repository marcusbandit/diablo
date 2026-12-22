import type { Hub } from "@diablo/hub";
import { useCallback, useSyncExternalStore } from "react";
import { errorText, useHub } from "../../lib/hub";
import { newClientId } from "../../lib/messages";
import { useToast } from "../../lib/toast";
import { fill, WORDS } from "../../lib/words";
import { keepLocal } from "./bytes";
import { fitting, type Attached } from "./files";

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

const SLOTS = 2;
let busy = 0;
const line: (() => void)[] = [];

async function inTurn<T>(job: () => Promise<T>): Promise<T> {
  if (busy < SLOTS) busy++;
  else await new Promise<void>((go) => line.push(go));
  try {
    return await job();
  } finally {
    const next = line.shift();
    if (next) next();
    else busy--;
  }
}

const waits = (room: string, key: string) => !!trays.get(room)?.some((f) => f.key === key);

const notSent = (name: string) => fill(WORDS.attachments.failed, { name });

type Tell = (text: string, tone: "fail") => void;

async function upload(hub: Hub, room: string, { key, file, name }: Attached, tell: Tell): Promise<void> {
  patch(room, key, { state: "uploading", error: undefined });
  try {
    const sent = await inTurn(async () => (waits(room, key) ? hub.uploadFile(file, name) : null));
    if (!sent) return;
    keepLocal(sent.id, file);
    patch(room, key, { state: "ready", sent });
  } catch (e) {
    if (!waits(room, key)) return;
    patch(room, key, { state: "failed", error: errorText(e) });
    tell(notSent(name), "fail");
  }
}

export type Attachments = ReturnType<typeof useAttachments>;

export function useAttachments(room: string, held = 0) {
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
      const { files: fresh, problems } = fitting([...picked], held + (trays.get(room) ?? NONE).length);
      for (const p of problems) toast(p, "fail");
      const items = fresh.map((file): Attached => ({ key: newClientId(), name: file.name, file, state: "uploading" }));
      if (!items.length) return;
      put(room, (have) => [...have, ...items]);
      for (const item of items) upload(hub, room, item, toast);
    },
    [hub, room, toast, held],
  );
  const retry = useCallback((item: Attached) => void upload(hub, room, item, toast), [hub, room, toast]);
  const remove = useCallback((key: string) => put(room, (have) => have.filter((f) => f.key !== key)), [room]);
  const clear = useCallback(() => put(room, () => NONE), [room]);

  const remind = () => {
    for (const f of files) if (f.state === "failed") toast(notSent(f.name), "fail");
  };

  return { files, ready: files.every((f) => f.state === "ready"), add, retry, remove, clear, remind };
}
