import { KIND_ICONS } from "../../blocks/artifact";
import { ARTIFACT_WORDS } from "../../lib/artifactWords";
import { excerpt } from "../../lib/find";
import { errorText } from "../../lib/hub";
import { openArtifact } from "../../lib/openArtifact";
import { WORDS } from "../../lib/words";
import type { PaletteSource } from "./registry";
import { openPanel } from "./store";

const W = WORDS.palette;

const rooms: PaletteSource = {
  id: "rooms",
  title: W.group_rooms,
  entries: ({ rooms, go }) =>
    rooms.map((s) => ({ id: s.id, title: s.name, icon: s.icon, words: s.brief, run: () => go({ view: "section", id: s.id }) })),
};

const pages: PaletteSource = {
  id: "pages",
  title: W.group_pages,
  entries: ({ go, parts }) => [
    { id: "search", title: WORDS.search.title, icon: "search", words: "find history messages", run: () => go({ view: "search", q: "" }) },
    { id: "approvals", title: "Approvals", icon: "shield", words: "questions asks", run: () => go({ view: "approvals" }) },
    { id: "always", title: WORDS.standing.tab_always, icon: "shield", words: "standing approvals rules", run: () => go({ view: "approvals", always: true }) },
    { id: "tasks", title: "Tasks", icon: "tasks", words: "threads work", run: () => go({ view: "tasks" }) },
    { id: "schedules", title: "Schedules", icon: "calendar", words: "reminders send later repeat cron", run: () => go({ view: "schedules" }) },
    { id: "memory", title: "Memory", icon: "memory", words: "facts", run: () => go({ view: "memory" }) },
    { id: "skills", title: "Skills", icon: "skills", words: "learned teach how to", run: () => go({ view: "skills" }) },
    ...(parts.includes("connections") ? [{ id: "connections", title: "Connections", icon: "connections", words: "mcp server service tools", run: () => go({ view: "connections" }) }] : []),
    ...(parts.includes("artifacts")
      ? [{ id: "artifacts", title: ARTIFACT_WORDS.title, icon: "artifacts", words: "pages documents charts made", run: () => go({ view: "artifacts" }) }]
      : []),
    ...(parts.includes("practice")
      ? [{ id: "japanese", title: "Japanese", icon: "japanese", words: "practice", run: () => go({ view: "japanese" }) }]
      : []),
    { id: "usage", title: "Usage", icon: "usage", words: "cost spend limits", run: () => go({ view: "usage" }) },
    { id: "devices", title: "Devices", icon: "devices", words: "pair phone browser", run: () => go({ view: "devices" }) },
    { id: "character", title: "Character", icon: "sparkles", words: "persona manner", run: () => go({ view: "character" }) },
    { id: "settings", title: "Settings", icon: "settings", words: "model reasoning voice keys", run: () => go({ view: "settings" }) },
  ],
};

const artifacts: PaletteSource = {
  id: "artifacts",
  title: ARTIFACT_WORDS.title,
  typedOnly: true,
  entries: async ({ hub, parts }) =>
    parts.includes("artifacts")
      ? (await hub.artifacts()).artifacts.map((a) => ({ id: a.id, title: a.title, icon: KIND_ICONS[a.kind] ?? "page", words: a.kind, note: a.label, run: () => openArtifact(a.id) }))
      : [],
};

const actions: PaletteSource = {
  id: "actions",
  title: W.group_actions,
  entries: ({ hub, go, route, theme, toggleTheme, toggleSidebar, notifications, toast }) => [
    ...(route.view === "section"
      ? [
          { id: "pins", title: WORDS.pins.open, icon: "pin", words: "saved bookmarks", run: () => openPanel("pins") },
          { id: "find", title: W.act_find, icon: "search", words: "search messages", keys: "Ctrl Shift F", run: () => openPanel("find") },
          {
            id: "stop",
            title: W.act_stop,
            icon: "stop",
            words: "cancel halt",
            run: () =>
              void hub.stopTurn(route.id).then(
                (stopped) => !stopped && toast("Nothing was running here"),
                (e) => toast(errorText(e), "fail"),
              ),
          },
        ]
      : []),
    {
      id: "theme",
      title: theme === "dark" ? W.act_theme_light : W.act_theme_dark,
      icon: theme === "dark" ? "sun" : "moon",
      words: "theme colours",
      run: toggleTheme,
    },
    { id: "sidebar", title: W.act_sidebar, icon: "sidebar", words: "menu", run: toggleSidebar },
    {
      id: "notifications",
      title: notifications.on ? WORDS.notifications.turn_off : WORDS.notifications.turn_on,
      icon: "bell",
      words: "alerts toasts",
      run: () => void notifications.set(!notifications.on),
    },
    { id: "shortcuts", title: W.act_shortcuts, icon: "keyboard", words: "keys hotkeys help", keys: "Ctrl /", run: () => openPanel("shortcuts") },
    { id: "intro", title: W.act_intro, icon: "flame", words: "help welcome onboarding", run: () => go({ view: "intro" }) },
  ],
};

const pinned: PaletteSource = {
  id: "pinned",
  title: W.group_pinned,
  entries: async ({ hub, go, sections }) =>
    (await hub.pins()).flatMap((p) => {
      const room = sections.find((s) => s.id === p.section);
      // A hidden room cannot be opened.
      if (!room) return [];
      return [{ id: String(p.id), title: excerpt(p.text, [], 110), icon: "pin", note: room.name, run: () => go({ view: "section", id: p.section, at: p.id }) }];
    }),
};

/** Every group of the palette, in the order it shows them. Add a source here to add a group. */
export const SOURCES: PaletteSource[] = [rooms, pages, artifacts, actions, pinned];
