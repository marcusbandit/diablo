export type Route =
  | { view: "section"; id: string; at?: number }
  | { view: "search"; q: string }
  | { view: "artifacts"; q?: string; kind?: string; deleted?: boolean }
  | { view: "artifact"; id: string; version?: number; section?: string }
  | { view: "approvals"; always?: boolean }
  | { view: "tasks" }
  | { view: "schedules" }
  | { view: "skills" }
  | { view: "connections" }
  | { view: "memory" }
  | { view: "japanese" }
  | { view: "usage" }
  | { view: "devices" }
  | { view: "character" }
  | { view: "settings"; section?: string }
  | { view: "intro" };

export function parseRoute(hash: string, main = "diablo"): Route {
  const path = hash.replace(/^#\/?/, "");
  const [head, ...rest] = path.split("/");
  if (head === "approvals") return rest[0] === "always" ? { view: "approvals", always: true } : { view: "approvals" };
  if (head === "tasks") return { view: "tasks" };
  if (head === "schedules") return { view: "schedules" };
  if (head === "skills") return { view: "skills" };
  if (head === "connections") return { view: "connections" };
  if (head === "memory") return { view: "memory" };
  if (head === "japanese") return { view: "japanese" };
  if (head === "usage") return { view: "usage" };
  if (head === "devices") return { view: "devices" };
  if (head === "intro") return { view: "intro" };
  if (head === "character") return { view: "character" };
  if (head === "settings") return { view: "settings", section: rest[0] };
  if (head === "search") return { view: "search", q: decoded(rest.join("/")) };
  if (head.startsWith("artifacts")) {
    const asked = new URLSearchParams(path.split("?")[1]);
    const [q, kind] = [asked.get("q"), asked.get("kind")];
    return { view: "artifacts", ...(q ? { q } : {}), ...(kind ? { kind } : {}), ...(asked.has("deleted") ? { deleted: true } : {}) };
  }
  const at = Number(rest[1]);
  const counts = Number.isInteger(at) && at > 0;
  if (head === "artifact" && rest[0]) return { view: "artifact", id: decoded(rest[0]), ...(counts ? { version: at } : {}), ...(rest[2] ? { section: decoded(rest[2]) } : {}) };
  if (head === "s" && rest[0]) return { view: "section", id: decoded(rest[0]), ...(counts ? { at } : {}) };
  return { view: "section", id: main };
}

function decoded(part: string): string {
  try {
    return decodeURIComponent(part);
  } catch {
    return part;
  }
}

export function routeHash(route: Route): string {
  if (route.view === "approvals") return route.always ? "#/approvals/always" : "#/approvals";
  if (route.view === "tasks") return "#/tasks";
  if (route.view === "schedules") return "#/schedules";
  if (route.view === "skills") return "#/skills";
  if (route.view === "connections") return "#/connections";
  if (route.view === "memory") return "#/memory";
  if (route.view === "japanese") return "#/japanese";
  if (route.view === "usage") return "#/usage";
  if (route.view === "devices") return "#/devices";
  if (route.view === "intro") return "#/intro";
  if (route.view === "character") return "#/character";
  if (route.view === "artifacts") {
    const asked = new URLSearchParams({ ...(route.q ? { q: route.q } : {}), ...(route.kind ? { kind: route.kind } : {}), ...(route.deleted ? { deleted: "1" } : {}) });
    return `#/artifacts${asked.size ? `?${asked}` : ""}`;
  }
  if (route.view === "artifact") {
    const more = route.section ? `/${route.version ?? "newest"}/${encodeURIComponent(route.section)}` : route.version ? `/${route.version}` : "";
    return `#/artifact/${encodeURIComponent(route.id)}${more}`;
  }
  if (route.view === "settings") return route.section ? `#/settings/${route.section}` : "#/settings";
  if (route.view === "search") return route.q ? `#/search/${encodeURIComponent(route.q)}` : "#/search";
  return `#/s/${encodeURIComponent(route.id)}${route.at ? `/${route.at}` : ""}`;
}
