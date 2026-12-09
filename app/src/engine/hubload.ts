import type { LoadSnapshot } from "./wire";

/** Why the hub most likely does not answer, from what the app saw last. */
export type Cause = "restarting" | "overloaded" | "busy" | "calm" | "unknown";

/** One stretch the hub could not be reached. Milliseconds. */
export type Outage = { from: number; to: number | null };

/**
 * What the app remembers about the hub between launches: the last load snapshot and when it
 * came, the last time any call went through, the restart the hub announced, and the recent
 * stretches it could not be reached. All times are milliseconds.
 */
export type HubWatch = {
  snapshot: LoadSnapshot | null;
  checkedAt: number | null;
  okAt: number | null;
  downSince: number | null;
  restarting: { at: number; reason: string } | null;
  outages: Outage[];
};

export const KEPT_OUTAGES = 10;
/** A snapshot older than this before the hub went away says nothing about why. */
export const SNAPSHOT_FRESH_MS = 10 * 60_000;
/** The hub said it restarts and is back in about 15 s; past this it is something else. */
export const RESTART_MS = 2 * 60_000;
/** A load poll at most this often; rounds come every minute while online. */
export const LOAD_EVERY_MS = 50_000;

export const emptyWatch = (): HubWatch => ({ snapshot: null, checkedAt: null, okAt: null, downSince: null, restarting: null, outages: [] });

export function readWatch(text: string | null): HubWatch {
  if (!text) return emptyWatch();
  try {
    const w = JSON.parse(text) as Partial<HubWatch>;
    return { ...emptyWatch(), ...w, outages: Array.isArray(w.outages) ? w.outages.slice(-KEPT_OUTAGES) : [] };
  } catch {
    return emptyWatch();
  }
}

/** A call went through: an open outage ends. */
export function reached(w: HubWatch, now: number): HubWatch {
  if (w.downSince == null) return { ...w, okAt: now };
  const outages = w.outages.map((o) => (o.to == null ? { ...o, to: now } : o));
  return { ...w, okAt: now, downSince: null, outages };
}

/** No hub answered: an outage starts, or the open one goes on. */
export function missed(w: HubWatch, now: number): HubWatch {
  if (w.downSince != null) return w;
  const outages = [...w.outages, { from: now, to: null }].slice(-KEPT_OUTAGES);
  return { ...w, downSince: now, outages };
}

export function loaded(w: HubWatch, snapshot: LoadSnapshot, now: number): HubWatch {
  return { ...reached(w, now), snapshot, checkedAt: now };
}

export function restarting(w: HubWatch, reason: string, now: number): HubWatch {
  return { ...w, restarting: { at: now, reason } };
}

/** The likeliest reason the hub is away now, or null while it answers. */
export function cause(w: HubWatch, now: number): Cause | null {
  if (w.downSince == null) return null;
  if (w.restarting && w.downSince - w.restarting.at <= RESTART_MS && now - w.restarting.at <= RESTART_MS) return "restarting";
  if (!w.snapshot || w.checkedAt == null || w.downSince - w.checkedAt > SNAPSHOT_FRESH_MS) return "unknown";
  return w.snapshot.level === "overloaded" ? "overloaded" : w.snapshot.level === "busy" ? "busy" : "calm";
}

/** 40 s, 4 min, 2 h. */
export function span(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.round(m / 60)} h`;
}

/** 1.2 GB, 640 MB. */
export function size(mb: number | null | undefined): string {
  if (mb == null) return "";
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
}
