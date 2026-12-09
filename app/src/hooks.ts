import type { AppHooks, Audit, Capability, Component, Filter, Shortcut, ShortcutIntent } from "../modules/diablo-phone";

/** What kind of hook a row shows. */
export type HookKind = "activity" | "service" | "receiver" | "provider" | "shortcut" | "action";

/** One hook of an app. `id` is the app's own key for it, the one its plain name is saved under. */
export type Hook = { id: string; kind: HookKind; title: string; lines: string[]; permission: string | null; haystack: string };

/** One line of the audit's app list, with the app's hooks for its page and for search. */
export type AppRow = { key: string; app: AppHooks; count: number; hooks: Hook[]; haystack: string };

/** Plain names of hooks, saved on the hub: package to hook id to name. */
export type Names = Record<string, Record<string, string>>;

/** The last part of a class name, so a long package does not push the useful bit off the line. */
export function shortName(name: string, pkg: string): string {
  if (name.startsWith(pkg + ".")) return name.slice(pkg.length);
  return name;
}

/** A filter's data entries as the URIs they match: https://example.com/path*. */
export function uris(filter: Filter): string[] {
  const schemes = [...new Set(filter.data.map((d) => d.scheme).filter((s): s is string => !!s))];
  const hosts = filter.data.filter((d) => d.host).map((d) => (d.port ? `${d.host}:${d.port}` : d.host!));
  const paths = filter.data
    .map((d) => d.path ?? (d.pathPrefix != null ? `${d.pathPrefix}*` : d.pathPattern ?? d.pathAdvancedPattern ?? (d.pathSuffix != null ? `*${d.pathSuffix}` : null)))
    .filter((p): p is string => p != null);
  const types = filter.data.map((d) => d.mimeType).filter((t): t is string => !!t);
  const out: string[] = [];
  for (const scheme of schemes.length ? schemes : [null]) {
    if (scheme == null) continue;
    if (!hosts.length) {
      out.push(`${scheme}:`);
      continue;
    }
    for (const host of hosts) {
      if (!paths.length) out.push(`${scheme}://${host}`);
      for (const path of paths) out.push(`${scheme}://${host}${path.startsWith("/") || path.startsWith("*") ? "" : "/"}${path}`);
    }
  }
  return [...out, ...types];
}

function filterLines(filters: Filter[]): string[] {
  const lines: string[] = [];
  for (const f of filters) {
    const actions = f.actions.filter(Boolean);
    const cats = f.categories.filter((c) => c && c !== "android.intent.category.DEFAULT");
    const data = uris(f);
    if (actions.length) lines.push(actions.join(", "));
    if (cats.length) lines.push(cats.join(", "));
    if (data.length) lines.push(data.join("  "));
  }
  return lines;
}

function intentLine(i: ShortcutIntent): string {
  return [i.action, i.data ?? i.url_template, i.class ?? i.package].filter(Boolean).join("  ");
}

function component(kind: HookKind, c: Component, pkg: string): Hook {
  const lines = filterLines(c.filters);
  if (kind === "provider" && c.authority) lines.unshift(`content://${c.authority}`);
  const permission = kind === "provider" ? (c.read_permission ?? c.write_permission ?? c.permission ?? null) : c.permission;
  const title = shortName(c.name, pkg);
  return { id: componentId(kind, c), kind, title, lines, permission, haystack: [title, c.name, ...lines, permission ?? ""].join("\n").toLowerCase() };
}

/** The id a component's plain name is saved under. */
export const componentId = (kind: HookKind, c: Component) => `${kind}|${c.name}`;

/** The id a shortcut's plain name is saved under. */
export const shortcutId = (s: Shortcut, i: number) => `shortcut|${s.id ?? s.label ?? s.intents[0]?.action ?? i}`;

/** The id an App Action's plain name is saved under. */
export const actionId = (c: Capability, i: number) => `action|${c.name ?? c.intents[0]?.url_template ?? c.intents[0]?.action ?? i}`;

/** Every hook of one app, kind by kind in the order its page shows them. */
export function hooksOf(app: AppHooks): Hook[] {
  return [
    ...app.activities.map((c) => component("activity", c, app.package)),
    ...app.services.map((c) => component("service", c, app.package)),
    ...app.receivers.map((c) => component("receiver", c, app.package)),
    ...app.providers.map((c) => component("provider", c, app.package)),
    ...app.shortcuts.map((s, i): Hook => {
      const title = s.label ?? s.id ?? "?";
      const lines = s.intents.map(intentLine).filter(Boolean);
      return { id: shortcutId(s, i), kind: "shortcut", title, lines, permission: null, haystack: [title, s.long_label ?? "", ...lines].join("\n").toLowerCase() };
    }),
    ...app.capabilities.map((c, i): Hook => {
      const title = c.name ?? "?";
      const lines = [...c.intents.map(intentLine), ...c.intents.flatMap((x) => x.parameters ?? []).map((p) => `${p.name ?? "?"} = {${p.key ?? "?"}}`)].filter(Boolean);
      return { id: actionId(c, i), kind: "action", title, lines, permission: null, haystack: [title, ...lines].join("\n").toLowerCase() };
    }),
  ];
}

/** Every app once, by name, with its hooks kept for search and its page. */
export function apps(audit: Audit): AppRow[] {
  const sorted = [...audit.apps].sort((a, b) => a.label.localeCompare(b.label, "en", { sensitivity: "base" }) || a.package.localeCompare(b.package));
  return sorted.map((app) => {
    const hooks = hooksOf(app);
    return { key: app.package, app, count: hooks.length, hooks, haystack: `${app.label}\n${app.package}`.toLowerCase() };
  });
}

/** The apps that match every word of a search, by their own name or by any of their hooks, plain names too. */
export function search(all: AppRow[], query: string, names: Names = {}): AppRow[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return all;
  return all.filter((row) => {
    if (words.every((w) => row.haystack.includes(w))) return true;
    const named = names[row.app.package] ?? {};
    return row.hooks.some((h) => {
      const plain = (named[h.id] ?? "").toLowerCase();
      return words.every((w) => h.haystack.includes(w) || plain.includes(w) || row.haystack.includes(w));
    });
  });
}

/** What the hub needs to name an app's hooks: each hook's id, kind, raw name and a few lines. */
export function naming(app: AppHooks): { package: string; label: string; hooks: { id: string; kind: HookKind; name: string; lines: string[] }[] } {
  return { package: app.package, label: app.label, hooks: hooksOf(app).map((h) => ({ id: h.id, kind: h.kind, name: h.title, lines: h.lines.slice(0, 6) })) };
}

/** How many of each kind an app has, for its header. */
export function counts(app: AppHooks): Record<HookKind, number> {
  return {
    activity: app.activities.length,
    service: app.services.length,
    receiver: app.receivers.length,
    provider: app.providers.length,
    shortcut: app.shortcuts.length,
    action: app.capabilities.length,
  };
}

/** The message that hands an app to Diablo; its hooks go along as an attached file. */
export function addPrompt(app: AppHooks): string {
  return `Marcus wants this app added to Diablo: ${app.label} (${app.package}). Here are its hooks. Add handling for them, and ask him in the chat if you need anything.`;
}

/** One app's audit as the file that goes with that message. */
export function appFile(audit: Audit, app: AppHooks): { name: string; text: string } {
  return { name: `${app.package}.hooks.json`, text: JSON.stringify({ generated: audit.generated, device: audit.device, sdk: audit.sdk, app }, null, 1) };
}
