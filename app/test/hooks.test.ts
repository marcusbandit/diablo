import { describe, expect, test } from "bun:test";

import type { AppHooks, Audit } from "../modules/diablo-phone";
import { addPrompt, appFile, counts, rows, search, shortName, uris } from "../src/hooks";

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

  test("apps go by name, each header followed by its hooks", () => {
    const all = rows(audit);
    expect(all.map((r) => r.kind)).toEqual(["app", "activity", "activity", "service", "provider", "shortcut", "action", "app"]);
    expect(all[0].kind === "app" && all[0].count).toBe(6);
    const provider = all.find((r) => r.kind === "provider");
    expect(provider && provider.kind !== "app" && provider.lines[0]).toBe("content://com.example.notes.files");
    expect(provider && provider.kind !== "app" && provider.permission).toBe("com.example.notes.READ");
  });

  test("search keeps the header of every app with a hit", () => {
    const hits = search(rows(audit), "notes.example.com");
    expect(hits.map((r) => r.key)).toEqual(["com.example.notes", "com.example.notes|activity|com.example.notes.LinkActivity"]);
  });

  test("an app found by name keeps all its hooks", () => {
    expect(search(rows(audit), "zoo").map((r) => r.key)).toEqual(["com.example.zoo"]);
    expect(search(rows(audit), "notes").length).toBe(7);
  });

  test("every word has to match", () => {
    expect(search(rows(audit), "send plain").map((r) => r.key)).toEqual(["com.example.notes", "com.example.notes|activity|com.example.notes.ShareActivity"]);
    expect(search(rows(audit), "send nothing-like-this")).toEqual([]);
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
