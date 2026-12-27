import { FILE_BYTES, type Picked } from "./drafts";

/** A photo of the meal he is about to log. `id` is the hub's copy once it went up, so a retry sends only the rest. */
export type Shot = Picked & { key: string; id: string | null };

/** Why a photo was not taken in: more than the meal may have, or a file the hub would refuse. */
export type Refused = "many" | "big" | null;

/** The new photos added after the ones he has, as many as the meal still has room for. */
export function gather(shots: Shot[], picked: Picked[], most: number, key: () => string): { shots: Shot[]; refused: Refused } {
  const fits = picked.filter((p) => p.size <= FILE_BYTES);
  const room = Math.max(0, most - shots.length);
  const added = fits.slice(0, room).map((p): Shot => ({ ...p, key: key(), id: null }));
  const refused: Refused = fits.length > room ? "many" : fits.length < picked.length ? "big" : null;
  return { shots: [...shots, ...added], refused };
}

export const without = (shots: Shot[], key: string) => shots.filter((s) => s.key !== key);

export const roomFor = (shots: Shot[], most: number) => Math.max(0, most - shots.length);

/** The hub's ids put on the photos they belong to, by key; a photo added meanwhile stays as it is. */
export const withIds = (shots: Shot[], ids: Record<string, string | null>) => shots.map((s) => (s.key in ids ? { ...s, id: ids[s.key] } : s));

/** Every photo sent again from scratch, when the hub no longer has the copies it was given. */
export const forget = (shots: Shot[]) => shots.map((s) => ({ ...s, id: null }));

/**
 * Sends every photo the hub does not have yet, one at a time since each is read whole into memory. The ones
 * that went up keep their id whatever happens to the rest, so the photos are never lost and a retry is short.
 * `failed` is the error of the upload that stopped it.
 */
export async function sendAll(shots: Shot[], upload: (shot: Shot) => Promise<string>, kept: (ids: Record<string, string>) => void): Promise<{ ids: string[] } | { failed: unknown }> {
  const ids: Record<string, string> = {};
  for (const shot of shots) {
    if (shot.id) continue;
    try {
      ids[shot.key] = await upload(shot);
      kept({ ...ids });
    } catch (failed) {
      return { failed };
    }
  }
  return { ids: shots.map((s) => s.id ?? ids[s.key]) };
}
