import type { Attached, Message } from "./wire";

/** What a file is kept from: one on the phone, bytes the app holds, or a picture on the hub. */
export type Source = { uri: string } | { bytes: () => Promise<BodyInit> } | { url: string; headers: Record<string, string> };

/** One folder of the app's own private storage. */
export interface Shelf {
  put(name: string, from: Source): Promise<void>;
  /** The bytes, or null when the file is gone. */
  read(name: string): Promise<BodyInit | null>;
  /** Where an Image can draw it from, or null when it is gone or has to be read first, as in a browser. */
  uri(name: string): string | null;
  remove(name: string): Promise<void>;
  /** `at` is when the file was kept, unix seconds. */
  list(): Promise<{ name: string; size: number; at: number }[]>;
}

/** `out` holds what he attached until the hub has it, `seen` the pictures of the recent conversation. */
export type Vault = { out: Shelf; seen: Shelf | null };

/** How much room pictures may take before the ones kept longest ago go. */
export const SEEN_BYTES = 200 * 1024 * 1024;
/** How many of the newest pictures are fetched before he looks at them, and how big one may be. */
export const AHEAD = 24;
export const AHEAD_BYTES = 10 * 1024 * 1024;

const PICTURES = ["image/jpeg", "image/png", "image/webp", "image/gif"];

export const isPicture = (f: Attached) => PICTURES.includes(f.media_type);

/** A name for a kept file that no other has and any file system takes. */
export function shelfName(name: string): string {
  const end = name.match(/\.[A-Za-z0-9]{1,8}$/)?.[0].toLowerCase() ?? "";
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}${end}`;
}

/** The hub's pictures in these messages, newest message first. */
export function picturesOf(messages: Message[]): string[] {
  const out = new Set<string>();
  for (const m of [...messages].sort((a, b) => b.ts - a.ts)) {
    const files = Array.isArray(m.meta?.attachments) ? (m.meta.attachments as Attached[]) : [];
    for (const f of files) if (f?.id && isPicture(f) && f.size <= AHEAD_BYTES) out.add(f.id);
    const blocks = Array.isArray(m.meta?.objects) ? m.meta.objects : [];
    for (const b of blocks as { kind?: unknown; file?: unknown }[]) if (typeof b?.file === "string" && b.file) out.add(b.file);
  }
  return [...out];
}

/** Lets go of what was kept longest ago until the rest fits. */
export async function trim(shelf: Shelf, limit = SEEN_BYTES): Promise<void> {
  const held = (await shelf.list()).sort((a, b) => a.at - b.at);
  let size = held.reduce((n, f) => n + f.size, 0);
  for (const f of held) {
    if (size <= limit) return;
    await shelf.remove(f.name);
    size -= f.size;
  }
}

export async function empty(shelf: Shelf | null): Promise<void> {
  if (shelf) for (const f of await shelf.list()) await shelf.remove(f.name);
}

export function memoryShelf(fetchFn: typeof fetch = fetch): Shelf & { data: Map<string, { bytes: ArrayBuffer; at: number }> } {
  const data = new Map<string, { bytes: ArrayBuffer; at: number }>();
  return {
    data,
    put: async (name, from) => {
      let bytes: BodyInit;
      if ("bytes" in from) bytes = await from.bytes();
      else if ("url" in from) {
        const got = await fetchFn(from.url, { headers: from.headers });
        if (!got.ok) throw new Error(`${got.status}`);
        bytes = await got.arrayBuffer();
      } else bytes = data.get(from.uri.replace("memory:", ""))?.bytes ?? new ArrayBuffer(0);
      data.set(name, { bytes: await new Response(bytes).arrayBuffer(), at: Date.now() / 1000 });
    },
    read: async (name) => data.get(name)?.bytes ?? null,
    uri: (name) => (data.has(name) ? `memory:${name}` : null),
    remove: async (name) => void data.delete(name),
    list: async () => [...data].map(([name, f]) => ({ name, size: f.bytes.byteLength, at: f.at })),
  };
}
