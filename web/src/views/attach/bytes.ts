import type { Hub } from "@diablo/hub";
import { HubError } from "@diablo/hub";
import { useEffect, useState } from "react";
import { useHub } from "../../lib/hub";

type Held = { users: number; blob: Promise<Blob>; url?: string };

const held = new Map<string, Held>();
// What he just sent from here, so a picture need not come back from the hub to be shown.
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
  if (it.url) URL.revokeObjectURL(it.url);
}

export type Picture = { url: string | null; state: "loading" | "shown" | "gone" | "failed" };

/** One stored picture as an address the page can show. The hub wants its token on every request, so a plain link will not do. */
export function usePicture(id: string, wanted = true): Picture {
  const { hub } = useHub();
  const [picture, setPicture] = useState<Picture>({ url: null, state: "loading" });
  useEffect(() => {
    if (!wanted) return;
    let left = false;
    const it = hold(hub, id);
    it.blob.then(
      (blob) => {
        if (left) return;
        it.url ??= URL.createObjectURL(blob);
        setPicture({ url: it.url, state: "shown" });
      },
      (e) => !left && setPicture({ url: null, state: isGone(e) ? "gone" : "failed" }),
    );
    return () => {
      left = true;
      release(id, it);
      setPicture({ url: null, state: "loading" });
    };
  }, [hub, id, wanted]);
  return picture;
}

/** The hub keeps files for 90 days. */
export const isGone = (e: unknown) => e instanceof HubError && e.status === 404;
