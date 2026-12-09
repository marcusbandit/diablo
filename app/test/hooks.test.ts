import { describe, expect, test } from "bun:test";

import type { AppHooks, Audit } from "../modules/diablo-phone";
import { actionId, addPrompt, appFile, apps, componentId, counts, hooksOf, naming, search, shortcutId, shortName, uris } from "../src/hooks";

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
