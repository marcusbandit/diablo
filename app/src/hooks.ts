import type { AppHooks, Audit, Component, Filter, ShortcutIntent } from "../modules/diablo-phone";

/** What kind of hook a row shows. */
export type HookKind = "activity" | "service" | "receiver" | "provider" | "shortcut" | "action";

/** One line of the audit list: an app's header, or one of its hooks under it. */
export type HookRow =
  | { key: string; kind: "app"; app: AppHooks; count: number; haystack: string }
  | { key: string; kind: HookKind; app: AppHooks; title: string; lines: string[]; permission: string | null; haystack: string };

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

function componentRow(app: AppHooks, kind: HookKind, c: Component): HookRow {
  const lines = filterLines(c.filters);
  if (kind === "provider" && c.authority) lines.unshift(`content://${c.authority}`);
  const permission = kind === "provider" ? (c.read_permission ?? c.write_permission ?? c.permission ?? null) : c.permission;
  const title = shortName(c.name, app.package);
  return { key: `${app.package}|${kind}|${c.name}`, kind, app, title, lines, permission, haystack: [title, c.name, ...lines, permission ?? ""].join("\n").toLowerCase() };
}

/** Every app's header and hooks in one flat list, apps by name, ready for a virtualized list. */
export function rows(audit: Audit): HookRow[] {
  const out: HookRow[] = [];
  const apps = [...audit.apps].sort((a, b) => a.label.localeCompare(b.label, "en", { sensitivity: "base" }) || a.package.localeCompare(b.package));
  for (const app of apps) {
    const hooks: HookRow[] = [
      ...app.activities.map((c) => componentRow(app, "activity", c)),
      ...app.services.map((c) => componentRow(app, "service", c)),
      ...app.receivers.map((c) => componentRow(app, "receiver", c)),
      ...app.providers.map((c) => componentRow(app, "provider", c)),
      ...app.shortcuts.map((s, i): HookRow => {
        const title = s.label ?? s.id ?? "?";
        const lines = s.intents.map(intentLine).filter(Boolean);
        return { key: `${app.package}|shortcut|${s.id ?? i}`, kind: "shortcut", app, title, lines, permission: null, haystack: [title, s.long_label ?? "", ...lines].join("\n").toLowerCase() };
      }),
      ...app.capabilities.map((c, i): HookRow => {
        const title = c.name ?? "?";
        const lines = [...c.intents.map(intentLine), ...c.intents.flatMap((x) => x.parameters ?? []).map((p) => `${p.name ?? "?"} = {${p.key ?? "?"}}`)].filter(Boolean);
        return { key: `${app.package}|action|${c.name ?? i}`, kind: "action", app, title, lines, permission: null, haystack: [title, ...lines].join("\n").toLowerCase() };
      }),
    ];
    out.push({ key: app.package, kind: "app", app, count: hooks.length, haystack: `${app.label}\n${app.package}`.toLowerCase() });
    out.push(...hooks);
  }
  return out;
}

/** The rows that match every word of a search; an app that matches by name keeps all its hooks. */
export function search(all: HookRow[], query: string): HookRow[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return all;
  const out: HookRow[] = [];
  let header: HookRow | null = null;
  let appHit = false;
  let shown = false;
  for (const row of all) {
    if (row.kind === "app") {
      header = row;
      appHit = words.every((w) => row.haystack.includes(w));
      shown = false;
      if (appHit) {
        out.push(row);
        shown = true;
      }
      continue;
    }
    const hit = appHit || words.every((w) => row.haystack.includes(w) || row.app.label.toLowerCase().includes(w) || row.app.package.includes(w));
    if (!hit) continue;
    if (!shown && header) {
      out.push(header);
      shown = true;
    }
    out.push(row);
  }
  return out;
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
