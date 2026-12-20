import { compareVersions } from "./update";

/** What one version changed, in one-liners. */
export type Change = { version: string; lines: string[] };

/** The most lines a card shows, the newest version's first. */
export const MOST_LINES = 5;

/** changes.json as a list. */
export const changeList = (byVersion: Record<string, string[]>): Change[] => Object.entries(byVersion).map(([version, lines]) => ({ version, lines }));

/** The lines of every version after `from` up to `to`, newest first; with no `from`, only those of `to`. */
export function linesBetween(changes: Change[], from: string | null, to: string): string[] {
  const within = changes.filter((c) => {
    const top = compareVersions(c.version, to);
    if (top == null || top > 0) return false;
    if (from == null) return top === 0;
    const low = compareVersions(c.version, from);
    return low != null && low > 0;
  });
  within.sort((a, b) => compareVersions(b.version, a.version) ?? 0);
  return [...new Set(within.flatMap((c) => c.lines))].slice(0, MOST_LINES);
}

/**
 * What the card says when the app opens: nothing on a fresh install or a version opened before,
 * else what came since the version opened last. An install from before versions were remembered
 * has no last one and gets this version's lines.
 */
export function openingLines(changes: Change[], last: string | null, installed: string, welcomed: boolean): string[] {
  if (last === installed || (last == null && !welcomed)) return [];
  return linesBetween(changes, last, installed);
}
