// The browser's side of the engine: IndexedDB for the store and the browser's own fetch. The
// hub serves this build at /app, so the hub is the page's own origin unless Metro was told
// another one for development.
import type { Disk, Secrets } from "./engine/disk";
import type { EngineOptions } from "./engine/engine";
import type { Shelf, Vault } from "./engine/vault";
import { known, type Persona } from "./persona";

const TOKEN = "diablo-token";

function indexed(name: string) {
  let opened: Promise<IDBDatabase> | null = null;
  const db = () =>
    (opened ??= new Promise((resolve, reject) => {
      const req = indexedDB.open(name, 1);
      req.onupgradeneeded = () => req.result.createObjectStore("kv");
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    }));
  return <T,>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>) =>
    db().then(
      (d) =>
        new Promise<T>((resolve, reject) => {
          const req = work(d.transaction("kv", mode).objectStore("kv"));
          req.onsuccess = () => resolve(req.result);
          req.onerror = () => reject(req.error);
        }),
    );
}

function indexedDisk(name: string): Disk {
  const run = indexed(name);
  return {
    read: async (key) => (await run<unknown>("readonly", (s) => s.get(key))) as string | null ?? null,
    write: async (key, value) => void (await run("readwrite", (s) => s.put(value, key))),
    remove: async (key) => void (await run("readwrite", (s) => s.delete(key))),
  };
}

type Kept = { blob: Blob; at: number };

function indexedShelf(name: string): Shelf {
  const run = indexed(name);
  const get = (key: string) => run<Kept | undefined>("readonly", (s) => s.get(key));
  return {
    put: async (key, from) => {
      const bytes = "bytes" in from ? await from.bytes() : await (await fetch("uri" in from ? from.uri : from.url, "url" in from ? { headers: from.headers } : undefined)).blob();
      const blob = await new Response(bytes).blob();
      await run("readwrite", (s) => s.put({ blob, at: Date.now() / 1000 }, key));
    },
    read: async (key) => (await get(key))?.blob ?? null,
    uri: () => null,
    remove: async (key) => void (await run("readwrite", (s) => s.delete(key))),
    list: async () => {
      const names = (await run("readonly", (s) => s.getAllKeys())).map(String);
      const held = await Promise.all(names.map(get));
      return names.flatMap((n, i) => (held[i] ? [{ name: n, size: held[i].blob.size, at: held[i].at }] : []));
    },
  };
}

/** The browser keeps the pictures it has seen itself. */
export const vault: Vault = { out: indexedShelf("diablo-outbox"), seen: null };
/** Two tabs would write over each other's drafts. */
export const draftsDisk: Disk | null = null;

const storage: Secrets = {
  get: async () => {
    try {
      return window.localStorage.getItem(TOKEN);
    } catch {
      return null;
    }
  },
  set: async (token) => {
    try {
      if (token) window.localStorage.setItem(TOKEN, token);
      else window.localStorage.removeItem(TOKEN);
    } catch {
      // a private window keeps nothing
    }
  },
};

function hubs(): string[] {
  const dev = process.env.EXPO_PUBLIC_DIABLO_HUBS;
  if (dev) return dev.split(",").map((h: string) => h.trim()).filter(Boolean);
  return [""];
}

export function platform(): EngineOptions {
  return {
    disk: indexedDisk("diablo-next"),
    vault,
    secrets: storage,
    fetch: (input, init) => fetch(input, init),
    hubs: hubs(),
    deviceName: "Browser",
    source: "web",
  };
}

/** The browser has no assistant. */
export async function assistLink(_known: (string | null)[]): Promise<{ hubs: string[]; token: string | null }> {
  return { hubs: [], token: null };
}

export const lastVersion = {
  read: async (): Promise<string | null> => null,
  write: async (_version: string) => undefined,
};

export const welcome = {
  seen: async () => true,
  mark: async () => undefined,
};

export const assistIntro = {
  seen: async () => true,
  mark: async () => undefined,
};

export const healthIntro = {
  seen: async () => true,
  mark: async () => undefined,
};

export const tripIntro = {
  seen: async () => true,
  mark: async () => undefined,
};

export const callsIntro = {
  seen: async () => true,
  mark: async () => undefined,
};

export const bedtimeIntro = {
  seen: async () => true,
  mark: async () => undefined,
};

export const mealsIntro = {
  seen: async () => true,
  mark: async () => undefined,
};

/** Whether replies show their voice cues. */
export const voiceCues = {
  read: async () => window.localStorage.getItem("diablo-voice-cues") === "1",
  write: async (on: boolean) => window.localStorage.setItem("diablo-voice-cues", on ? "1" : "0"),
};

/** Only the phone reads replies out loud. */
export const readAloud = {
  read: async () => false,
  write: async (_on: boolean) => undefined,
};

export const agentPick = {
  read: async () => known(window.localStorage.getItem("diablo-agent-pick")),
  write: async (who: Persona | null) => (who ? window.localStorage.setItem("diablo-agent-pick", who) : window.localStorage.removeItem("diablo-agent-pick")),
};

/** How he takes part in Japanese practice from this browser: the Listening and Speaking toggles. */
export const practiceIo = {
  read: async () => window.localStorage.getItem("diablo-practice-io"),
  write: async (value: string) => window.localStorage.setItem("diablo-practice-io", value),
};

/** The browser shares the file where it can, and otherwise saves it. */
export async function shareText(name: string, text: string): Promise<void> {
  const file = new File([text], name, { type: "text/markdown" });
  if (typeof navigator.canShare === "function" && navigator.canShare({ files: [file] })) {
    await navigator.share({ files: [file], title: name });
    return;
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
