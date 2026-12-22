/**
 * The frame an artifact's page runs in (docs/artifacts.md, The sandbox). Its scripts run, so it must not
 * reach the hub, the token, the app around it or the network. Three things hold it, each on its own:
 *
 *   the sandbox attribute   an opaque origin: no storage, cookies or DOM of the app, no popups, no
 *                           dialogs, no downloads, and no way to send the tab itself elsewhere
 *   the page's CSP          nothing loads and nothing is sent. It stands in front of everything the
 *                           page brings, so the page can only make it stricter
 *   the app's CSP           frame-src 'none' in index.html: the frame cannot go to another address,
 *                           which a page's own CSP does not cover
 *
 * Two things get past all three. Firefox reads ahead in a page's source and fetches a srcset before the
 * policy holds, so there a script writes the page into the frame, after the policy (pageDoc). And a <link>
 * that asks the browser to connect early or to prerender does so in Chrome whatever the policy says. So no
 * link element ever exists in the page, nor a frame inside it, which would bring fresh copies of what the
 * prelude takes away: both are renamed in its source (tame), and Trusted Types and the prelude do the same
 * for whatever its scripts make.
 *
 * All of it works over plain http; none of it needs a secure context. web/test/sandbox.py proves it in
 * Chrome and in Firefox.
 */

/** No allow-same-origin, ever: with allow-scripts it would hand the page the app's origin and the token. */
export const PAGE_SANDBOX = "allow-scripts allow-forms";
/** For a drawing, or a page that is only looked at. */
export const STILL_SANDBOX = "";

const QUIET = "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; font-src data:; form-action 'none'; base-uri 'none'";
const SCRIPTED = `${QUIET}; script-src 'unsafe-inline'; media-src data: blob:; connect-src 'none'; frame-src 'none'; worker-src 'none'; webrtc 'block'; require-trusted-types-for 'script'; trusted-types default`;

/** Elements a page may not have, and what stands in their place. Nothing they are for works in the sandbox. */
const TAMED: Record<string, string> = {
  link: "meta", embed: "meta", iframe: "x-iframe", frame: "meta", object: "x-object", portal: "x-portal", fencedframe: "x-fencedframe",
};
const TAGS = new RegExp(`<(/?)(${Object.keys(TAMED).join("|")})(?![\\w-])`, "gi");

export function tame(html: string): string {
  return html.replace(TAGS, (_, slash: string, name: string) => `<${slash}${TAMED[name.toLowerCase()]}`);
}

const THEME_VARS = ["bg", "raised", "sunken", "ink", "muted", "faint", "line", "accent", "ok", "warn", "fail"];

export type Style = { getPropertyValue(name: string): string };

/** The app's colours as CSS variables, and a page that starts out looking like the app. */
export function themeCss(style: Style): string {
  const vars = THEME_VARS.map((name) => `--${name}:${style.getPropertyValue(`--${name}`).trim() || "initial"};`).join("");
  return (
    `:root{${vars}--font-sans:"Source Sans 3",system-ui,sans-serif;--font-mono:ui-monospace,monospace;color-scheme:light dark}` +
    `html,body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font-sans)}`
  );
}

/**
 * Runs in the page before anything of its own. The app's side treats all it sends as a stranger's words
 * (readFrame), because the page can send the same. It gives the page a storage that forgets, since an
 * opaque origin has none and many pages break without it, takes away the ways out a CSP does not stop
 * in every browser, and reports errors, clicked links and the text he marks. Text, not a function, so no build step rewrites it.
 */
const PRELUDE = String.raw`(() => {
  const app = window.parent;
  const tell = (what) => app.postMessage({ artifact: 1, ...what }, "*");
  const text = (value) => String(value).slice(0, 500);
  for (const name of ["localStorage", "sessionStorage"]) {
    const kept = new Map();
    const store = {
      getItem: (key) => kept.has(String(key)) ? kept.get(String(key)) : null,
      setItem: (key, value) => { kept.set(String(key), String(value)); },
      removeItem: (key) => { kept.delete(String(key)); },
      clear: () => kept.clear(),
      key: (index) => [...kept.keys()][index] ?? null,
      get length() { return kept.size; },
    };
    Object.defineProperty(window, name, { value: store, configurable: true });
  }
  const gone = (on, name) => { if (on) Object.defineProperty(on, name, { value: undefined, configurable: false, writable: false }); };
  for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection", "mozRTCPeerConnection", "XSLTProcessor"]) gone(window, name);
  for (const on of [window.Element, window.ShadowRoot]) gone(on && on.prototype, "setHTML");
  gone(Document, "parseHTML");
  /* The page may change every built-in, so what follows uses only plain indexing and what it took before the page ran. */
  const swap = Object.assign(Object.create(null), TAMED);
  const low = Object.create(null);
  for (const c of "abcdefghijklmnopqrstuvwxyz") { low[c] = c; low[c.toUpperCase()] = c; }
  const tame = (html) => {
    let out = "";
    for (let i = 0; i < html.length; i++) {
      if (html[i] !== "<") { out += html[i]; continue; }
      const slash = html[i + 1] === "/" ? "/" : "";
      let end = i + 1 + slash.length;
      let name = "";
      while (end < html.length && low[html[end]] && name.length < 12) name += low[html[end++]];
      if (swap[name]) { out += "<" + slash + swap[name]; i = end - 1; }
      else out += "<";
    }
    return out;
  };
  if (window.trustedTypes) {
    window.trustedTypes.createPolicy("default", { createHTML: (html) => tame(html), createScript: (code) => code });
    gone(window, "trustedTypes");
  }
  const { apply } = Reflect;
  const kind = (name) => {
    let last = "";
    for (let i = 0; i < name.length; i++) last = name[i] === ":" ? "" : last + (low[name[i]] || name[i]);
    return swap[last] || name;
  };
  const named = (on, method, at) => {
    const real = on[method];
    Object.defineProperty(on, method, {
      configurable: false, writable: false,
      value: function (a, b, c) {
        const name = kind(at ? (b === null ? "" : "" + b) : "" + a);
        return at ? apply(real, this, method === "createDocument" ? [a, name, c || null] : [a, name]) : apply(real, this, [name]);
      },
    });
  };
  named(Document.prototype, "createElement", 0);
  named(Document.prototype, "createElementNS", 1);
  named(DOMImplementation.prototype, "createDocument", 1);
  if (window.CustomElementRegistry) {
    const define = CustomElementRegistry.prototype.define;
    Object.defineProperty(CustomElementRegistry.prototype, "define", {
      configurable: false, writable: false, value: function (name, made) { return apply(define, this, [name, made]); },
    });
  }
  window.addEventListener("error", (e) => {
    if (e.message) tell({ kind: "error", text: text(e.message), line: WRITTEN ? 0 : e.lineno || 0 });
  });
  window.addEventListener("unhandledrejection", (e) => {
    tell({ kind: "error", text: text((e.reason && e.reason.message) || e.reason), line: 0 });
  });
  let marked = "";
  const mark = () => {
    const now = String(window.getSelection() || "").trim().slice(0, 2000);
    if (now !== marked) tell({ kind: "mark", text: marked = now });
  };
  for (const name of ["pointerup", "keyup"]) window.addEventListener(name, () => setTimeout(mark, 0));
  window.addEventListener("click", (e) => {
    const link = e.target instanceof Element ? e.target.closest("a[href]") : null;
    if (!link || e.defaultPrevented) return;
    const href = link.getAttribute("href") || "";
    e.preventDefault();
    if (href.startsWith("#")) {
      const to = document.getElementById(decodeURIComponent(href.slice(1)));
      if (to) to.scrollIntoView();
      else if (href === "#" || href === "#top") window.scrollTo(0, 0);
    } else if (/^https?:/i.test(href)) tell({ kind: "link", url: href.slice(0, 2000) });
  });
})()`.replace("TAMED", JSON.stringify(TAMED)).replace(/\s*\n\s*/g, " ");

const SKIP_DNS = `<meta http-equiv="x-dns-prefetch-control" content="off">`;
const start = (policy: string, style: Style) =>
  `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy}">${SKIP_DNS}<style>${themeCss(style)}</style>`;

/** Whether a browser may fetch from a page's source before the page's policy holds. Chrome does not: it passes
 * web/test/sandbox.py with the page in the source. Any other is taken to, as Firefox does. */
export const readsAhead = (agent: string): boolean => !/Chrome\//.test(agent);

/** The page an artifact runs as. All of what stands in front is one line, so a line in an error is the page's own.
 * `written` keeps the page out of the source: a script writes it and is gone. No browser counts lines in there
 * from the top of the page, so an error then comes without one. */
export function pageDoc(html: string, style: Style, written = true): string {
  const before = `${start(SCRIPTED, style)}<script>${PRELUDE.replace("WRITTEN", String(written))}</script>`;
  if (!written) return before + tame(html);
  return `${before}<script>document.currentScript.remove();document.write(${JSON.stringify(tame(html)).replace(/</g, "\\u003c")})</script>`;
}

/** A page that is only looked at: no script runs in it, so none can write it, and a srcset is no srcset. */
export function stillDoc(html: string, style: Style): string {
  return `${start(QUIET, style)}${tame(html).replace(/\bsrcset(?=\s*=)/gi, "data-srcset")}`;
}

export type FrameNews = { kind: "error"; text: string; line: number } | { kind: "link"; url: string } | { kind: "mark"; text: string };

/** What the page in `frame` says, or null for anything else. The page can write whatever it likes here, so it
 * is only ever shown or quoted, never obeyed: a link opens after he has seen where it goes. */
export function readFrame(event: { source: unknown; data: unknown }, frame: unknown): FrameNews | null {
  if (!frame || event.source !== frame || !event.data || typeof event.data !== "object") return null;
  const data = event.data as Record<string, unknown>;
  if (data.artifact !== 1) return null;
  if (data.kind === "error" && typeof data.text === "string" && data.text.trim())
    return { kind: "error", text: data.text.trim().slice(0, 500), line: typeof data.line === "number" && data.line > 0 ? Math.floor(data.line) : 0 };
  if (data.kind === "mark" && typeof data.text === "string") return { kind: "mark", text: data.text.trim().slice(0, 2000) };
  if (data.kind !== "link" || typeof data.url !== "string" || data.url.length > 2000) return null;
  try {
    const url = new URL(data.url);
    return url.protocol === "https:" || url.protocol === "http:" ? { kind: "link", url: url.href } : null;
  } catch {
    return null;
  }
}
