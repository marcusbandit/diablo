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
  const had = trays.get(room) ?? NONE;
  const next = change(had);
  for (const f of had) if (!next.some((n) => n.key === f.key)) f.stop?.abort();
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
  const stop = new AbortController();
  patch(room, key, { state: "uploading", error: undefined, stop });
  try {
    const sent = await inTurn(async () => (waits(room, key) ? hub.uploadFile(file, name, stop.signal) : null));
    if (!sent) return;
    keepLocal(sent.id, new Blob([file], { type: sent.media_type }));
    patch(room, key, { state: "ready", sent });
  } catch (e) {
    if (!waits(room, key)) return;
    patch(room, key, { state: "failed", error: errorText(e) });
    tell(notSent(name), "fail");
  }
}

export const emptyTray = (room: string) => put(room, () => NONE);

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
      if (problems.length) toast(problems.join("\n"), "fail");
      const items = fresh.map((file): Attached => ({ key: newClientId(), name: file.name, file, state: "uploading" }));
      if (!items.length) return;
      put(room, (have) => [...have, ...items]);
      for (const item of items) upload(hub, room, item, toast);
    },
    [hub, room, toast, held],
  );
  const retry = useCallback((item: Attached) => void upload(hub, room, item, toast), [hub, room, toast]);
  const remove = useCallback((key: string) => put(room, (have) => have.filter((f) => f.key !== key)), [room]);
  const clear = useCallback(() => emptyTray(room), [room]);

  const remind = () => {
    const failed = files.filter((f) => f.state === "failed");
    if (failed.length) toast(failed.map((f) => notSent(f.name)).join("\n"), "fail");
  };

  return { files, ready: files.every((f) => f.state === "ready"), add, retry, remove, clear, remind };
}
