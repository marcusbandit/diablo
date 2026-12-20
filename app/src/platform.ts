// The phone's side of the engine: SQLite for the store, the keystore for the token, expo/fetch
// so the event stream arrives as it is sent. The browser's side is platform.web.ts.
import Constants from "expo-constants";
import * as Device from "expo-device";
import * as SecureStore from "expo-secure-store";
import { Directory, File, Paths } from "expo-file-system";
import { openDatabaseAsync, type SQLiteDatabase } from "expo-sqlite";
import { fetch as expoFetch } from "expo/fetch";
import { Share } from "react-native";

import type { Disk, Secrets } from "./engine/disk";
import type { EngineOptions } from "./engine/engine";
import type { Fetch } from "./engine/hub";
import type { Shelf, Vault } from "./engine/vault";
import { outbox } from "../modules/diablo-outbox";
import { known, type Persona } from "./persona";

const TOKEN = "hub-token";

function sqliteDisk(name: string): Disk {
  let opened: Promise<SQLiteDatabase> | null = null;
  const db = () =>
    (opened ??= openDatabaseAsync(name).then(async (d) => {
      await d.execAsync("PRAGMA journal_mode = WAL; CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);");
      return d;
    }));
  return {
    read: async (key) => (await (await db()).getFirstAsync<{ value: string }>("SELECT value FROM kv WHERE key = ?", [key]))?.value ?? null,
    write: async (key, value) => {
      await (await db()).runAsync("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", [key, value]);
    },
    remove: async (key) => {
      await (await db()).runAsync("DELETE FROM kv WHERE key = ?", [key]);
    },
  };
}

/** A folder under the app's private files, which no other app and no backup sees. */
function folder(name: string): Shelf {
  const dir = new Directory(Paths.document, name);
  let names: Set<string> | null = null;
  // Read once: an Image asks for its file on every change of state.
  const held = () => {
    if (names) return names;
    dir.create({ intermediates: true, idempotent: true });
    return (names = new Set(dir.list().flatMap((f) => (f instanceof File && !f.name.endsWith(PART) ? [f.name] : []))));
  };
  const at = (file: string) => new File(dir, safe(file));
  return {
    put: async (file, from) => {
      held();
      // Written beside its place and then moved there, so a file is whole or not there.
      const part = new File(dir, safe(file) + PART);
      if ("uri" in from) await new File(from.uri).copy(part, { overwrite: true });
      else if ("url" in from) await File.downloadFileAsync(from.url, part, { headers: from.headers, idempotent: true });
      else await part.write(new Uint8Array(await new Response(await from.bytes()).arrayBuffer()));
      await part.move(at(file), { overwrite: true });
      held().add(safe(file));
    },
    read: async (file) => (at(file).exists ? ((await at(file).arrayBuffer()) as BodyInit) : null),
    uri: (file) => (held().has(safe(file)) ? at(file).uri : null),
    remove: async (file) => {
      held().delete(safe(file));
      if (at(file).exists) at(file).delete();
    },
    list: async () => [...held()].map((n) => ({ name: n, size: new File(dir, n).size, at: (new File(dir, n).modificationTime ?? 0) / 1000 })),
  };
}

const PART = ".part";
const safe = (name: string) => name.replace(/[^\w.-]/g, "_");

export const disk = sqliteDisk("diablo-next.db");
export const vault: Vault = { out: folder("outbox"), seen: folder("pictures") };
/** What he has written and not sent survives the app being closed. */
export const draftsDisk: Disk | null = disk;

const keystore: Secrets = {
  get: () => SecureStore.getItemAsync(TOKEN),
  set: (token) => (token ? SecureStore.setItemAsync(TOKEN, token) : SecureStore.deleteItemAsync(TOKEN)),
};

/** The hubs this build knows: Metro's EXPO_PUBLIC_DIABLO_HUBS for a dev hub, else app.config's. */
function hubs(): string[] {
  const dev = process.env.EXPO_PUBLIC_DIABLO_HUBS;
  if (dev) return dev.split(",").map((h: string) => h.trim()).filter(Boolean);
  const listed = (Constants.expoConfig?.extra as { hubs?: unknown } | undefined)?.hubs;
  return Array.isArray(listed) ? listed.filter((h): h is string => typeof h === "string" && h.length > 0) : [];
}

function deviceName(): string {
  const maker = Device.manufacturer ?? "";
  const model = Device.modelName ?? "Android phone";
  return maker && !model.toLowerCase().startsWith(maker.toLowerCase()) ? `${maker} ${model}` : model;
}

export function platform(): EngineOptions {
  return {
    disk,
    vault,
    later: (waiting) => outbox.later(waiting),
    secrets: keystore,
    fetch: expoFetch as unknown as Fetch,
    hubs: hubs(),
    deviceName: deviceName(),
    source: "phone",
  };
}

/** The hubs and this device's token, for the assistant, which talks to the hub on its own. */
export async function assistLink(current: string | null): Promise<{ hubs: string[]; token: string | null }> {
  const all = [current, ...hubs()].filter((h): h is string => !!h);
  return { hubs: [...new Set(all)], token: await SecureStore.getItemAsync(TOKEN) };
}

/** Whether the assistant introduction has been through once. */
/** Whether the first launch's welcome ran. */
export const welcome = {
  seen: async () => (await SecureStore.getItemAsync("welcome-seen-1")) === "1",
  mark: () => SecureStore.setItemAsync("welcome-seen-1", "1"),
};

export const assistIntro = {
  // The key moved when his ears joined the introduction, so a phone that saw it before sees that step once.
  seen: async () => (await SecureStore.getItemAsync("assist-intro-seen-2")) === "1",
  mark: () => SecureStore.setItemAsync("assist-intro-seen-2", "1"),
};

/** Whether the health introduction opened once by itself. */
export const healthIntro = {
  seen: async () => (await SecureStore.getItemAsync("health-intro-seen")) === "1",
  mark: () => SecureStore.setItemAsync("health-intro-seen", "1"),
};

/** Whether the trips introduction opened once by itself. */
export const tripIntro = {
  seen: async () => (await SecureStore.getItemAsync("trip-intro-seen")) === "1",
  mark: () => SecureStore.setItemAsync("trip-intro-seen", "1"),
};

/** Whether the calls introduction opened once by itself. */
export const callsIntro = {
  seen: async () => (await SecureStore.getItemAsync("calls-intro-seen")) === "1",
  mark: () => SecureStore.setItemAsync("calls-intro-seen", "1"),
};

/** Whether the bedtime introduction opened once by itself. */
export const bedtimeIntro = {
  seen: async () => (await SecureStore.getItemAsync("bedtime-intro-seen")) === "1",
  mark: () => SecureStore.setItemAsync("bedtime-intro-seen", "1"),
};

/** Whether the Google Health introduction opened once by itself. */
export const mealsIntro = {
  seen: async () => (await SecureStore.getItemAsync("meals-intro-seen")) === "1",
  mark: () => SecureStore.setItemAsync("meals-intro-seen", "1"),
};

/** The version of the app that was opened last, for the What changed card. */
export const lastVersion = {
  read: () => SecureStore.getItemAsync("last-version"),
  write: (version: string) => SecureStore.setItemAsync("last-version", version),
};

/** Whether replies show their voice cues. */
export const voiceCues = {
  read: async () => (await SecureStore.getItemAsync("voice-cues")) === "1",
  write: (on: boolean) => SecureStore.setItemAsync("voice-cues", on ? "1" : "0"),
};

/** Whether replies to what he sends from here are read out loud. */
export const readAloud = {
  read: async () => (await SecureStore.getItemAsync("read-aloud")) === "1",
  write: (on: boolean) => SecureStore.setItemAsync("read-aloud", on ? "1" : "0"),
};

export const agentPick = {
  read: async () => known(await SecureStore.getItemAsync("agent-pick")),
  write: (who: Persona | null) => (who ? SecureStore.setItemAsync("agent-pick", who) : SecureStore.deleteItemAsync("agent-pick")),
};

/** How he takes part in Japanese practice from this phone: the Listening and Speaking toggles. */
export const practiceIo = {
  read: () => SecureStore.getItemAsync("practice-io"),
  write: (value: string) => SecureStore.setItemAsync("practice-io", value),
};

/** Hands a text file to the share sheet: Markdown he can keep, send or save. */
export async function shareText(name: string, text: string): Promise<void> {
  await Share.share({ message: text, title: name });
}
