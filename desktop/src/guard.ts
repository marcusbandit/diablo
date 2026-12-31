/** What the app does with an address a page wants to open. A "still" one opens in a window without scripts. */
export type Door = "inside" | "still" | "browser" | "refuse";

const OUTSIDE = new Set(["http:", "https:", "mailto:", "tel:"]);

export function doorFor(target: string, hub: string | null): Door {
  let url: URL;
  try {
    url = new URL(target);
  } catch {
    return "refuse";
  }
  if (hub && url.origin === hub) {
    if (url.protocol === "blob:") return "still";
    if (/^https?:$/.test(url.protocol)) return "inside";
  }
  return OUTSIDE.has(url.protocol) ? "browser" : "refuse";
}

const ALLOWED = new Set(["notifications", "clipboard-sanitized-write", "fullscreen"]);

/** What the hub's page may use of the computer. Everything not named here is refused. */
export function mayUse(permission: string, from: string | null | undefined, hub: string | null, media: readonly string[] = []): boolean {
  if (!hub || !from) return false;
  try {
    if (new URL(from).origin !== hub) return false;
  } catch {
    return false;
  }
  if (permission === "media") return media.length > 0 && media.every((kind) => kind === "audio");
  return ALLOWED.has(permission);
}

/** Who sent a call: only the page in the window itself, never a frame inside it, and only from this address. */
export function isPage(frame: { url: string; top: boolean } | null, sameWindow: boolean, page: "hub" | "connect", at: { hub: string | null; connect: string }): boolean {
  if (!frame || !frame.top || !sameWindow) return false;
  if (page === "connect") return frame.url.split(/[?#]/)[0] === at.connect;
  try {
    const url = new URL(frame.url);
    return !!at.hub && url.origin === at.hub && url.pathname.startsWith("/app/");
  } catch {
    return false;
  }
}
