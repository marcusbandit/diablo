import { FileMode, type File } from "expo-file-system";

import { streamFetch } from "./streamFetch";

const TELL_MS = 100;

/** A file from the hub, written as it arrives. It goes through the app's own fetch, where the hub proves itself first (modules/diablo-wire). */
export async function download(url: string, headers: Record<string, string>, to: File, onProgress?: (written: number, total: number) => void): Promise<void> {
  const reply = await streamFetch(url, { headers });
  if (!reply.ok || !reply.body) throw new Error(`the hub answered ${reply.status}`);
  const total = Number(reply.headers.get("content-length")) || -1;
  to.create({ overwrite: true, intermediates: true });
  const out = to.open(FileMode.WriteOnly);
  let written = 0;
  let told = 0;
  const body = reply.body.getReader();
  try {
    for (let next = await body.read(); !next.done; next = await body.read()) {
      await out.writeBytes(next.value);
      written += next.value.byteLength;
      const now = Date.now();
      if (now - told < TELL_MS) continue;
      told = now;
      onProgress?.(written, total);
    }
    if (total > 0 && written !== total) throw new Error(`${written} of ${total} bytes came`);
  } finally {
    out.close();
    void body.cancel().catch(() => undefined);
  }
}
