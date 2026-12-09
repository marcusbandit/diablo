import { useSyncExternalStore } from "react";

import { phone, type Audit } from "../modules/diablo-phone";
import { rows, type HookRow } from "./hooks";

export type AuditState = {
  audit: Audit | null;
  rows: HookRow[];
  phase: "idle" | "loading" | "reading" | "ready" | "failed";
  done: number;
  total: number;
  upload: "idle" | "sending" | "sent" | "failed";
};

let state: AuditState = { audit: null, rows: [], phase: "idle", done: 0, total: 0, upload: "idle" };
const listeners = new Set<() => void>();

function set(patch: Partial<AuditState>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}

function take(audit: Audit | null) {
  set({ audit, rows: audit ? rows(audit) : [], phase: audit ? "ready" : "failed" });
}

async function upload() {
  set({ upload: "sending" });
  try {
    await phone.uploadAudit();
    set({ upload: "sent" });
  } catch {
    set({ upload: "failed" });
  }
}

/** The hook audit: read once per visit, kept for the detail pages, sent to the hub when read. */
export const audits = {
  get: () => state,
  subscribe: (fn: () => void) => {
    listeners.add(fn);
    return () => listeners.delete(fn);
  },
  /** Reads every installed app again, then sends the result to the hub. */
  run: async () => {
    if (state.phase === "reading") return;
    set({ phase: "reading", done: 0, total: 0, upload: "idle" });
    const sub = phone.onAuditProgress(({ done, total }) => set({ done, total }));
    let fresh = false;
    try {
      const audit = await phone.audit();
      take(audit);
      fresh = audit != null;
    } catch {
      set({ phase: "failed" });
    } finally {
      sub.remove();
    }
    if (fresh) void upload();
  },
  /** The audit kept on the phone from last time, when this visit has none yet. */
  load: async () => {
    if (state.audit || state.phase === "reading" || state.phase === "loading") return;
    set({ phase: "loading" });
    const kept = await phone.lastAudit().catch(() => null);
    if (audits.get().phase !== "loading") return;
    if (kept) take(kept);
    else set({ phase: "idle" });
  },
  upload,
};

export function useAudit(): AuditState {
  return useSyncExternalStore(audits.subscribe, audits.get, audits.get);
}
