export type Mark = { read: number; last: number; line: number | null; stale: boolean; share: boolean };

export type Arrival = { id: number; from: "theirs" | "own" | "other"; seen: boolean; open: boolean };

export const startAt = (id: number): Mark => ({ read: id, last: id, line: null, stale: false, share: false });

export const waiting = (m: Mark): boolean => m.last > m.read;

function arrive(m: Mark, a: Arrival): Mark {
  if (a.id <= m.read) return m;
  const had = waiting(m);
  if (a.from === "own") {
    const rest = m.last > a.id;
    return { read: a.id, last: Math.max(m.last, a.id), line: rest ? (m.line != null && m.line > a.id ? m.line : m.last) : null, stale: false, share: true };
  }
  if (a.from !== "theirs") return m;
  const last = Math.max(m.last, a.id);
  if (a.seen) return had ? { ...m, last } : { ...m, read: a.id, last, share: true };
  const fresh = m.line == null || m.stale || (!had && !a.open) || (had && a.id < m.line);
  return { ...m, last, line: fresh ? a.id : m.line, stale: fresh ? false : m.stale };
}

export const arrived = (m: Mark, list: Arrival[]): Mark => [...list].sort((a, b) => a.id - b.id).reduce(arrive, m);

export const seenTo = (m: Mark, id: number): Mark => (id > m.read ? { ...m, read: id, last: Math.max(m.last, id), share: true } : m);

export function said(m: Mark): Mark {
  if (!waiting(m) && m.line == null) return m;
  return { ...m, read: m.last, line: null, stale: false, share: m.share || waiting(m) };
}

export const left = (m: Mark): Mark => (waiting(m) || m.line == null ? m : { ...m, line: null, stale: false });

export const hidden = (m: Mark): Mark => (waiting(m) || m.line == null || m.stale ? m : { ...m, stale: true });

export function elsewhere(m: Mark, id: number, theirs: number[]): Mark {
  if (id <= m.read) return m;
  const line = m.line == null || m.line > id ? m.line : (theirs.filter((t) => t > id).sort((a, b) => a - b)[0] ?? null);
  return { ...m, read: id, last: Math.max(m.last, id), line, stale: false };
}

export function reach(m: Mark, lines: { id: number; theirs: boolean; shown: boolean }[]): number {
  let to = m.read;
  for (const l of lines) {
    if (l.id <= m.read) continue;
    if (l.theirs && !l.shown) break;
    to = l.id;
  }
  return to;
}
