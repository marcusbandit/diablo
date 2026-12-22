export type Route =
  | { view: "section"; id: string }
  | { view: "approvals" }
  | { view: "tasks" }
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
  if (head === "approvals") return { view: "approvals" };
  if (head === "tasks") return { view: "tasks" };
  if (head === "memory") return { view: "memory" };
  if (head === "japanese") return { view: "japanese" };
  if (head === "usage") return { view: "usage" };
  if (head === "devices") return { view: "devices" };
  if (head === "intro") return { view: "intro" };
  if (head === "character") return { view: "character" };
  if (head === "settings") return { view: "settings", section: rest[0] };
  if (head === "s" && rest[0]) return { view: "section", id: decodeURIComponent(rest[0]) };
  return { view: "section", id: main };
}

export function routeHash(route: Route): string {
  if (route.view === "approvals") return "#/approvals";
  if (route.view === "tasks") return "#/tasks";
  if (route.view === "memory") return "#/memory";
  if (route.view === "japanese") return "#/japanese";
  if (route.view === "usage") return "#/usage";
  if (route.view === "devices") return "#/devices";
  if (route.view === "intro") return "#/intro";
  if (route.view === "character") return "#/character";
  if (route.view === "settings") return route.section ? `#/settings/${route.section}` : "#/settings";
  return `#/s/${encodeURIComponent(route.id)}`;
}
