import type { Hub } from "@diablo/hub";
import { HubError } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { useHub } from "../../lib/hub";
import { seenUrl } from "../../lib/seen";

type Held = { users: number; blob: Promise<Blob>; url?: Promise<string | null> };

const held = new Map<string, Held>();
const local = new Map<string, Blob>();
const LOCAL = 24;

export function keepLocal(id: string, file: Blob): void {
  local.set(id, file);
  if (local.size > LOCAL) local.delete(local.keys().next().value as string);
}

export function bytesOf(hub: Hub, id: string): Promise<Blob> {
  const mine = local.get(id);
  return mine ? Promise.resolve(mine) : (held.get(id)?.blob ?? hub.fileBytes(id));
}

function hold(hub: Hub, id: string): Held {
  let it = held.get(id);
  if (!it) {
    it = { users: 0, blob: bytesOf(hub, id) };
    held.set(id, it);
  }
  it.users++;
  return it;
}

function release(id: string, it: Held): void {
  if (--it.users > 0) return;
  if (held.get(id) === it) held.delete(id);
  void it.url?.then((url) => url && URL.revokeObjectURL(url));
}

export type Picture = { url: string | null; state: "loading" | "shown" | "gone" | "failed"; again: () => void };

export function usePicture(id: string, wanted = true): Picture {
  const { hub, link } = useHub();
  const [round, setRound] = useState(0);
  const again = useCallback(() => setRound((r) => r + 1), []);
  const [picture, setPicture] = useState<Omit<Picture, "again">>({ url: null, state: "loading" });
  useEffect(() => {
    if (!wanted) return;
    let left = false;
    const it = hold(hub, id);
    it.blob.then((blob) => (left ? null : (it.url ??= seenUrl(blob)))).then(
      (url) => !left && setPicture({ url, state: url ? "shown" : "failed" }),
      (e) => !left && setPicture({ url: null, state: isGone(e) ? "gone" : "failed" }),
    );
    return () => {
      left = true;
      release(id, it);
      setPicture({ url: null, state: "loading" });
    };
  }, [hub, id, wanted, round]);
  useEffect(() => {
    if (link === "live" && picture.state === "failed") again();
  }, [link]);
  return { ...picture, again };
}

export const isGone = (e: unknown) => e instanceof HubError && e.status === 404;
