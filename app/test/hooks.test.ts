import { describe, expect, test } from "bun:test";

import type { AppHooks, Audit } from "../modules/diablo-phone";
import { actionId, actionIntent, addPrompt, appFile, apps, componentId, componentIntent, recipeBody, shortcutIntent, counts, hooksOf, naming, search, shortcutId, shortName, uris } from "../src/hooks";

const app = (extra: Partial<AppHooks>): AppHooks => ({
  package: "com.example.app",
  label: "Example",
  version: "1.0",
  system: false,
  launchable: true,
  activities: [],
  services: [],
  receivers: [],
  providers: [],
  shortcuts: [],
  capabilities: [],
  dynamic_shortcuts: "not readable",
  ...extra,
});

const notes = app({
  package: "com.example.notes",
  label: "Notes",
  activities: [
    {
      name: "com.example.notes.ShareActivity",
      permission: null,
      filters: [{ actions: ["android.intent.action.SEND"], categories: ["android.intent.category.DEFAULT"], data: [{ mimeType: "text/plain" }], auto_verify: false }],
    },
    {
      name: "com.example.notes.LinkActivity",
      permission: null,
      filters: [
        {
          actions: ["android.intent.action.VIEW"],
          categories: ["android.intent.category.BROWSABLE"],
          data: [{ scheme: "https" }, { host: "notes.example.com" }, { pathPrefix: "/n/" }],
          auto_verify: true,
        },
      ],
    },
  ],
  services: [{ name: "com.example.notes.SyncService", permission: "com.example.notes.SYNC", filters: [] }],
  providers: [{ name: "com.example.notes.Files", permission: null, filters: [], authority: "com.example.notes.files", read_permission: "com.example.notes.READ", write_permission: null, grant_uri: true }],
  shortcuts: [{ id: "new", label: "New note", long_label: "Write a new note", enabled: true, intents: [{ action: "com.example.notes.NEW", class: "com.example.notes.Main" }], source: "static" }],
  capabilities: [{ name: "actions.intent.CREATE_THING", intents: [{ url_template: "example://create{?name}", parameters: [{ name: "thing.name", key: "name", required: false }] }], parameters: [] }],
});

const audit: Audit = { generated: 1_700_000_000, device: "Example phone", sdk: 36, apps: [app({ package: "com.example.zoo", label: "Zoo" }), notes] };

describe("hook audit list", () => {
  test("a data block reads as the links it opens", () => {
    expect(uris(notes.activities[1].filters[0])).toEqual(["https://notes.example.com/n/*"]);
    expect(uris(notes.activities[0].filters[0])).toEqual(["text/plain"]);
    expect(uris({ actions: [], categories: [], data: [{ scheme: "geo" }], auto_verify: false })).toEqual(["geo:"]);
  });

  test("the list is the apps, by name, each with its hooks kept for its page", () => {
    const all = apps(audit);
    expect(all.map((r) => r.key)).toEqual(["com.example.notes", "com.example.zoo"]);
    expect(all[0].count).toBe(6);
    expect(all[1].count).toBe(0);
    expect(all[0].hooks.map((h) => h.kind)).toEqual(["activity", "activity", "service", "provider", "shortcut", "action"]);
    const provider = all[0].hooks.find((h) => h.kind === "provider");
    expect(provider?.lines[0]).toBe("content://com.example.notes.files");
    expect(provider?.permission).toBe("com.example.notes.READ");
  });

  test("each hook has the id its plain name is saved under", () => {
    expect(hooksOf(notes).map((h) => h.id)).toEqual([
      "activity|com.example.notes.ShareActivity",
      "activity|com.example.notes.LinkActivity",
      "service|com.example.notes.SyncService",
      "provider|com.example.notes.Files",
      "shortcut|new",
      "action|actions.intent.CREATE_THING",
    ]);
    expect(componentId("activity", notes.activities[0])).toBe("activity|com.example.notes.ShareActivity");
    expect(shortcutId(notes.shortcuts[0], 0)).toBe("shortcut|new");
    expect(shortcutId({ ...notes.shortcuts[0], id: null }, 3)).toBe("shortcut|New note");
    expect(shortcutId({ ...notes.shortcuts[0], id: null, label: null, intents: [] }, 3)).toBe("shortcut|3");
    expect(actionId(notes.capabilities[0], 0)).toBe("action|actions.intent.CREATE_THING");
  });

  test("search finds an app by its name or by any of its hooks", () => {
    expect(search(apps(audit), "notes.example.com").map((r) => r.key)).toEqual(["com.example.notes"]);
    expect(search(apps(audit), "zoo").map((r) => r.key)).toEqual(["com.example.zoo"]);
    expect(search(apps(audit), "").length).toBe(2);
  });

  test("search reads the plain names too", () => {
    const names = { "com.example.notes": { "receiver|x": "Nothing", "service|com.example.notes.SyncService": "Syncs your notes" } };
    expect(search(apps(audit), "syncs your", names).map((r) => r.key)).toEqual(["com.example.notes"]);
    expect(search(apps(audit), "syncs your").map((r) => r.key)).toEqual([]);
  });

  test("every word has to match, the app's name counting for each", () => {
    expect(search(apps(audit), "send plain").map((r) => r.key)).toEqual(["com.example.notes"]);
    expect(search(apps(audit), "notes plain").map((r) => r.key)).toEqual(["com.example.notes"]);
    expect(search(apps(audit), "send nothing-like-this")).toEqual([]);
  });

  test("an app goes to the hub to be named with ids, kinds, raw names and a few lines", () => {
    const body = naming(notes);
    expect(body.package).toBe("com.example.notes");
    expect(body.label).toBe("Notes");
    expect(body.hooks[0]).toEqual({ id: "activity|com.example.notes.ShareActivity", kind: "activity", name: ".ShareActivity", lines: ["android.intent.action.SEND", "text/plain"] });
    expect(body.hooks.length).toBe(6);
  });

  test("names shorten inside their own package only", () => {
    expect(shortName("com.example.notes.ShareActivity", "com.example.notes")).toBe(".ShareActivity");
    expect(shortName("org.other.Thing", "com.example.notes")).toBe("org.other.Thing");
  });

  test("counts per kind", () => {
    expect(counts(notes)).toEqual({ activity: 2, service: 1, receiver: 0, provider: 1, shortcut: 1, action: 1 });
  });

  test("Add to Diablo sends his words and the one app's hooks", () => {
    expect(addPrompt(notes)).toContain("Marcus wants this app added to Diablo: Notes (com.example.notes). Here are its hooks.");
    const file = appFile(audit, notes);
    expect(file.name).toBe("com.example.notes.hooks.json");
    const parsed = JSON.parse(file.text);
    expect(parsed.app.package).toBe("com.example.notes");
    expect(parsed.apps).toBeUndefined();
  });
});

describe("the intent that fires a hook", () => {
  const link = notes.activities[1];
  const share = notes.activities[0];

  test("an activity opens by its class, with its first action and no wildcard link", () => {
    expect(componentIntent("activity", share, notes.package)).toEqual({
      intent: { op: "activity", component: "com.example.notes/com.example.notes.ShareActivity", action: "android.intent.action.SEND", flags: ["NEW_TASK"] },
      params: [],
    });
  });

  test("an activity that needs a link with a wildcard, or a component behind a permission, has none", () => {
    expect(componentIntent("activity", link, notes.package)).toBeNull();
    expect(componentIntent("receiver", { ...share, permission: "com.example.notes.PRIVATE" }, notes.package)).toBeNull();
  });

  test("a link with no wildcard goes in as data", () => {
    const c = { name: "com.example.notes.OpenActivity", permission: null, filters: [{ actions: ["android.intent.action.VIEW"], categories: [], data: [{ scheme: "example" }, { host: "open" }], auto_verify: false }] };
    expect(componentIntent("activity", c, notes.package)?.intent.data).toBe("example://open");
  });

  test("a receiver is a broadcast and a service a service, a provider has none", () => {
    const c = { name: "com.example.notes.Sync", permission: null, filters: [{ actions: ["com.example.notes.SYNC"], categories: [], data: [], auto_verify: false }] };
    expect(componentIntent("receiver", c, notes.package)?.intent).toEqual({ op: "broadcast", component: "com.example.notes/com.example.notes.Sync", action: "com.example.notes.SYNC" });
    expect(componentIntent("service", c, notes.package)?.intent.op).toBe("service");
    expect(componentIntent("provider", c, notes.package)).toBeNull();
  });

  test("a shortcut fires its first step", () => {
    expect(shortcutIntent(notes.shortcuts[0], notes.package)?.intent).toEqual({ op: "activity", action: "com.example.notes.NEW", component: "com.example.notes/com.example.notes.Main", flags: ["NEW_TASK"] });
    expect(shortcutIntent({ ...notes.shortcuts[0], intents: [] }, notes.package)).toBeNull();
    expect(shortcutIntent({ ...notes.shortcuts[0], intents: [{ package: "com.example.notes" }] }, notes.package)).toBeNull();
    const step = notes.shortcuts[0].intents[0];
    expect(shortcutIntent({ ...notes.shortcuts[0], intents: [{ ...step, extras: { id: true as unknown as string } }] }, notes.package)).toBeNull();
    expect(shortcutIntent({ ...notes.shortcuts[0], intents: [{ ...step, data: "example://note/{id}" }] }, notes.package)).toBeNull();
  });

  test("an app action keeps plain slots as params and gives up on other template syntax", () => {
    const plain = { name: "a", parameters: [], intents: [{ url_template: "example://create/{name}" }] };
    expect(actionIntent(plain, notes.package)).toEqual({
      intent: { op: "activity", action: "android.intent.action.VIEW", data: "example://create/{name}", package: "com.example.notes", flags: ["NEW_TASK"] },
      params: ["name"],
    });
    expect(actionIntent(notes.capabilities[0], notes.package)).toBeNull();
    expect(actionIntent({ name: "b", parameters: [], intents: [{}] }, notes.package)).toBeNull();
  });

  test("the request carries the hook's id and title", () => {
    const hook = componentIntent("activity", share, notes.package)!;
    expect(recipeBody(notes.package, "activity|com.example.notes.ShareActivity", "Share a note", hook)).toEqual({ app: "com.example.notes", hook: "activity|com.example.notes.ShareActivity", title: "Share a note", intent: hook.intent, params: [] });
  });
});
