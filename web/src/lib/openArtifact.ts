import type { Message } from "@diablo/hub";
import { useSyncExternalStore } from "react";
import { blocksOf } from "./messages";

/** The artifact beside the chat. `version` is null for its newest; `byHim` is false when a reply opened it. */
export type OpenArtifact = { id: string; version: number | null; byHim: boolean } | null;

/** Below this the viewer covers the chat, so it only opens when he taps. */
export const BESIDE = "(min-width: 1100px)";
const FRESH_S = 60;

let open: OpenArtifact = null;
const listeners = new Set<() => void>();

function set(next: OpenArtifact): void {
  open = next;
  for (const l of listeners) l();
}

export function openArtifact(id: string, version: number | null = null): void {
  set({ id, version, byHim: true });
}

export function closeArtifact(): void {
  if (open) set(null);
}

/** The id of the last artifact in replies that just came, or null. */
export function broughtBy(messages: Message[], now: number): string | null {
  for (const message of [...messages].reverse()) {
    if (message.role !== "assistant" || now - message.ts > FRESH_S) continue;
    const block = blocksOf(message).filter((b) => b.kind === "artifact" && b.type !== "video" && typeof b.artifact === "string").pop();
    if (block) return String(block.artifact);
  }
  return null;
}

/** Shows what a reply that just came made, when there is room beside the chat and he has not opened one himself. */
export function offerArtifact(messages: Message[]): void {
  if (open?.byHim) return;
  const id = broughtBy(messages, Date.now() / 1000);
  if (id && id !== open?.id && window.matchMedia(BESIDE).matches) set({ id, version: null, byHim: false });
}

export const openedArtifact = (): OpenArtifact => open;

export function useOpenArtifact(): OpenArtifact {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => open,
  );
}
