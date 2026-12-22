import type { PickedFile } from "@diablo/hub";

const MOST = 8 * 1024 * 1024;
const FILE_MOST = 128 * 1024;
const SKIPPED = /^(?:.*?\/)?(?:node_modules|__pycache__|\.git)(?=\/|$)/;

type Found = Pick<File, "name" | "size" | "webkitRelativePath" | "arrayBuffer">;

/** The files he picked as the hub takes them, or null when they are too much at once. One that is too large for a skill goes by name alone, and so does a folder no skill needs. */
export async function picked(files: Found[]): Promise<PickedFile[] | null> {
  const kept = files.map((file) => ({ file, path: file.webkitRelativePath || file.name })).filter(({ path }) => !SKIPPED.test(path));
  const skipped = [...new Set(files.flatMap((file) => SKIPPED.exec(file.webkitRelativePath || file.name)?.[0] ?? []))].map((path) => ({ path, data: null }));
  const sent = kept.map((each) => ({ ...each, sent: files.length === 1 || each.file.size <= FILE_MOST }));
  if (sent.reduce((all, each) => all + (each.sent ? each.file.size : 0), 0) > MOST || sent.length > 5000) return null;
  const taken = await Promise.all(sent.map(async ({ file, path, sent }) => ({ path, data: sent ? base64(new Uint8Array(await file.arrayBuffer())) : null })));
  return taken.length ? [...taken, ...skipped] : [];
}

export function base64(bytes: Uint8Array): string {
  let text = "";
  for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(text);
}
