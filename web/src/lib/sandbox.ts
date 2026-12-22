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
 * Some things get past all three. Firefox reads ahead in a page's source and fetches a srcset before the
 * policy holds, so there a script writes the page into the frame, after the policy (pageDoc). A <link> that
 * asks the browser to connect early or to prerender does so whatever the policy says, and a <meta> turns name
 * lookups back on. So none of them ever exists in the page, nor a frame inside it, which would bring fresh
 * copies of what the prelude takes away: they are renamed in its source (tame), and Trusted Types and the
 * prelude do the same for whatever its scripts make. A click in the browser's own way (middle, ctrl, shift)
 * opens a tab from any sandbox, so the prelude stops those. Firefox also lets a frame go back in the tab's
 * history, which the prelude takes away, and take the keyboard, which the app takes back (keepFocus).
 *
 * One thing stays: a browser connects to a host before it finds out that the page may not go there, and the page
 * chooses the name. docs/artifacts.md says what that can carry.
 *
 * All of it works over plain http; none of it needs a secure context. web/test/sandbox.py proves it in
 * Chrome and in Firefox.
 */

/** No allow-same-origin, ever: with allow-scripts it would hand the page the app's origin and the token. */
export const PAGE_SANDBOX = "allow-scripts allow-forms";
/** For a drawing, or a page that is only looked at. */
export const STILL_SANDBOX = "";

const QUIET = "default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; font-src data:; form-action 'none'; base-uri 'none'";
const SCRIPTED = `${QUIET}; script-src 'unsafe-inline'; media-src data: blob:; connect-src 'none'; frame-src 'none'; worker-src 'none'; require-trusted-types-for 'script'; trusted-types default`;

/** Elements a page may not have, and what stands in their place. Nothing they are for works in the sandbox.
 * The policy has a base do nothing, and it needs no closing tag and may stand in a head, as a link or a meta. */
const TAMED: Record<string, string> = {
  link: "base", meta: "base", embed: "base", frame: "base", iframe: "x-iframe", object: "x-object", portal: "x-portal", fencedframe: "x-fencedframe",
};
const NAMES = Object.keys(TAMED).join("|");
const OPENS = new RegExp(`<(?=(?:${NAMES})(?![\\w-]))(.)`, "gi");
/** Stands after a `<` in a script that is only text to the browser, so that no tag begins there. The prelude
 * leaves it out when the page reads that text. */
const APART = "\uE000";
const CODE = /^$|(java|ecma)script|^module$|json|^importmap$/i;
const HIDES = /shadowrootmode/gi;

/** Markup without the elements a page may not have. What stands in for a meta or a link says so, for the page's own
 * lookups (the prelude). In an attribute the text stays the same. */
function rename(markup: string): string {
  let tag = false;
  let quote = "";
  return markup.replace(HIDES, "data-$&").replace(/<(\/?)([a-z][\w-]*)?|["'>]/gi, (found, slash?: string, name?: string) => {
    const was = name?.toLowerCase() ?? "";
    if (quote) {
      if (found === quote) quote = "";
      return Object.hasOwn(TAMED, was) ? `&lt;${found.slice(1)}` : found;
    }
    if (found === ">") tag = false;
    else if (found[0] !== "<") quote = tag ? found : "";
    else if (name) {
      tag = true;
      if (Object.hasOwn(TAMED, was)) return `<${slash}${TAMED[was]}${!slash && TAMED[was] === "base" ? ` data-tag="${was}"` : ""}`;
    }
    return found;
  });
}

/** The inside of a script. In code the name keeps its meaning, since `i<frame` is no tag: \u0066rame is the same name,
 * and the same text in a string or in JSON. */
function respell(code: string, type: string): string {
  const spelt = (letter: string) => `\\u00${letter.charCodeAt(0).toString(16)}`;
  if (!CODE.test(type)) return code.replace(OPENS, `<${APART}$1`).replace(HIDES, (name) => name[0] + APART + name.slice(1));
  return code.replace(OPENS, (_, letter: string) => `<${spelt(letter)}`).replace(HIDES, (name) => spelt(name[0]) + name.slice(1));
}

/** A page's source without the elements it may not have, and without a shadow root the prelude cannot look into.
 * Whether something is markup, an attribute or a script is a guess, and a page can fool it. Every answer leaves no tag a
 * browser would make such an element of, so a wrong guess only spoils the page's own text. */
export function tame(html: string): string {
  return html
    .split(/(<script\b[^>]*>[\s\S]*?(?=<\/script|$))/i)
    .map((part, at) => {
      if (at % 2 === 0) return rename(part);
      const code = part.indexOf(">") + 1;
      const type = /\stype\s*=\s*["']?\s*([^"'\s>]*)/i.exec(part.slice(0, code))?.[1] ?? "";
      return rename(part.slice(0, code)) + respell(part.slice(code), type);
    })
    .join("");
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
 *
 * The page may change every built-in, so whatever guards something uses plain indexing and what it took
 * before the page ran.
 */
const PRELUDE = String.raw`((page) => {
  const { apply } = Reflect;
  const app = window.parent;
  const tell = (what) => app.postMessage({ artifact: 1, ...what }, "*");
  const text = (value) => String(value).slice(0, 500);
  const fix = (on, name, value) => Object.defineProperty(on, name, { value, configurable: false, writable: false });
  const getter = (on, name) => { const { get } = Object.getOwnPropertyDescriptor(on, name); return (of) => apply(get, of, []); };

  for (const name of ["localStorage", "sessionStorage"]) {
    const kept = new Map();
    const does = {
      getItem: (key) => kept.has(String(key)) ? kept.get(String(key)) : null,
      setItem: (key, value) => { kept.set(String(key), String(value)); },
      removeItem: (key) => { kept.delete(String(key)); },
      clear: () => kept.clear(),
      key: (index) => [...kept.keys()][index] ?? null,
    };
    const own = (key) => typeof key === "string" && kept.has(key);
    const store = new Proxy(Object.create(Storage.prototype), {
      get: (_, key) => Object.hasOwn(does, key) ? does[key] : key === "length" ? kept.size : own(key) ? kept.get(key) : Reflect.get(Storage.prototype, key, store),
      set: (_, key, value) => { does.setItem(key, value); return true; },
      has: (_, key) => own(key) || key in Storage.prototype,
      deleteProperty: (_, key) => { does.removeItem(key); return true; },
      ownKeys: () => [...kept.keys()],
      getOwnPropertyDescriptor: (_, key) => own(key) ? { value: kept.get(key), writable: true, enumerable: true, configurable: true } : undefined,
    });
    Object.defineProperty(window, name, { value: store, configurable: true });
  }

  /* What a CSP does not stop: WebRTC, and markup that goes past Trusted Types. Browsers keep adding methods for
     the latter, so all that end in HTML go, but for the ones known to ask the policy below. */
  for (const name of ["RTCPeerConnection", "webkitRTCPeerConnection", "mozRTCPeerConnection", "XSLTProcessor", "Sanitizer"]) if (name in window) fix(window, name, undefined);
  const asks = ["getHTML", "insertAdjacentHTML"];
  for (const name of Object.getOwnPropertyNames(window)) {
    const type = Object.getOwnPropertyDescriptor(window, name).value;
    if (typeof type !== "function") continue;
    for (const on of [type, type.prototype]) {
      for (const method of on ? Object.getOwnPropertyNames(on) : []) {
        if (/HTML(Unsafe)?$/.test(method) && !asks.includes(method) && typeof Object.getOwnPropertyDescriptor(on, method).value === "function") fix(on, method, undefined);
      }
    }
  }

  const swap = Object.assign(Object.create(null), TAMED);
  const banned = Object.keys(swap);
  const low = Object.create(null);
  for (const c of "abcdefghijklmnopqrstuvwxyz") { low[c] = c; low[c.toUpperCase()] = c; }
  const ends = Object.assign(Object.create(null), { " ": 1, "\t": 1, "\n": 1, "\f": 1, "\r": 1, "/": 1, ">": 1, "<": 1 });
  /* A name in a markup's tag may have a prefix, which XML drops. */
  const tame = (html) => {
    let out = "";
    for (let i = 0; i < html.length; i++) {
      out += html[i];
      if (html[i] !== "<") continue;
      if (html[i + 1] === "/") out += html[++i];
      let from = i + 1;
      let end = from;
      let name = "";
      for (; end < html.length && !ends[html[end]]; end++) {
        if (html[end] === ":") { from = end + 1; name = ""; }
        else name += low[html[end]] || html[end];
      }
      if (!swap[name]) continue;
      for (i++; i < from; i++) out += html[i];
      out += html[from - 1] === "/" || swap[name] !== "base" ? swap[name] : 'base data-tag="' + name + '"';
      i = end - 1;
    }
    return out;
  };
  let known = null;
  if (window.trustedTypes) {
    window.trustedTypes.createPolicy("default", { createHTML: (html) => { const was = known; known = null; return was === html ? html : tame(html); }, createScript: (code) => code });
    fix(window, "trustedTypes", undefined);
  }

  const XHTML = "http://www.w3.org/1999/xhtml";
  const kind = (name) => {
    let last = "";
    for (let i = 0; i < name.length; i++) last = name[i] === ":" ? "" : last + (low[name[i]] || name[i]);
    return swap[last] || name;
  };
  const { setAttribute, getAttribute } = Element.prototype;
  const named = (on, method, at) => {
    const real = on[method];
    fix(on, method, function (a, b, c) {
      const was = at ? (b === null ? "" : "" + b) : "" + a;
      const name = kind(was);
      const made = at ? apply(real, this, method === "createDocument" ? [a, name, c || null] : [a, name]) : apply(real, this, [name]);
      if (name === "base" && method !== "createDocument") apply(setAttribute, made, ["data-tag", was.toLowerCase()]);
      return made;
    });
  };
  named(Document.prototype, "createElement", 0);
  named(Document.prototype, "createElementNS", 1);
  named(DOMImplementation.prototype, "createDocument", 1);
  const define = CustomElementRegistry.prototype.define;
  fix(CustomElementRegistry.prototype, "define", function (name, made) { return apply(define, this, [name, made]); });

  /* The frame's own metas have done their work. */
  for (const meta of [...document.getElementsByTagName("meta")]) meta.remove();
  /* A page finds its own metas and links under their old names. Only for its comfort: nothing leans on it. */
  const old = (selector) => ("" + selector).replace(/(^|[\s,>+~(])(meta|link)(?![\w-])/gi, (_, before, name) => before + ":is(" + name + ',base[data-tag="' + name.toLowerCase() + '"])');
  for (const type of [Document, DocumentFragment, Element]) {
    for (const method of ["querySelector", "querySelectorAll", "matches", "closest"]) {
      const real = type.prototype[method];
      if (real) type.prototype[method] = function (selector) { return apply(real, this, [old(selector)]); };
    }
    const real = type.prototype.getElementsByTagName;
    if (real) type.prototype.getElementsByTagName = function (name) { return /^(meta|link)$/i.test(name) ? this.querySelectorAll(name) : apply(real, this, [name]); };
  }
  for (const name of ["name", "content", "rel", "media"]) {
    Object.defineProperty(HTMLBaseElement.prototype, name, { configurable: true, get() { return this.getAttribute(name) ?? ""; }, set(value) { this.setAttribute(name, value); } });
  }
  /* What tame put into a script that is no code is not there for who reads it. */
  for (const [type, name] of [[Node, "textContent"], [Element, "innerHTML"], [HTMLElement, "innerText"], [HTMLScriptElement, "text"]]) {
    const { get, set } = Object.getOwnPropertyDescriptor(type.prototype, name);
    const mark = "APART";
    Object.defineProperty(type.prototype, name, { configurable: true, enumerable: true, set, get() { const all = apply(get, this, []); return all && all.includes(mark) ? all.replaceAll(mark, "") : all; } });
  }

  /* XML has prefixes, entities and other ways to spell a name, so there the elements go once they are made. */
  const { parseFromString } = DOMParser.prototype;
  const { getElementsByTagNameNS } = Document.prototype;
  const { remove } = Element.prototype;
  fix(DOMParser.prototype, "parseFromString", function (markup, type) {
    const source = "" + markup;
    const as = "" + type;
    if (as === "text/html") return apply(parseFromString, this, [source, as]);
    known = source;
    let made;
    try { made = apply(parseFromString, this, [source, as]); } finally { known = null; }
    for (let i = 0; i <= banned.length; i++) {
      const found = apply(getElementsByTagNameNS, made, [XHTML, i < banned.length ? banned[i] : "template"]);
      while (found[0]) apply(remove, found[0], []);
    }
    return made;
  });

  /* One parser reads all that is written, so a tag could come in two halves. What is written goes in as a whole. */
  const { write } = Document.prototype;
  const { insertAdjacentHTML } = Element.prototype;
  let held = "";
  let after = null;
  const put = (words, end) => {
    if (!held) {
      after = document.currentScript;
      queueMicrotask(() => {
        const html = held;
        held = "";
        if (after && after.isConnected) apply(insertAdjacentHTML, after, ["beforebegin", html]);
        else if (document.body) document.body.innerHTML = html;
      });
    }
    held += words.join("") + end;
  };
  fix(Document.prototype, "write", function (...words) { put(words, ""); });
  fix(Document.prototype, "writeln", function (...words) { put(words, "\n"); });
  fix(Document.prototype, "open", function () { return this; });
  fix(Document.prototype, "close", function () {});

  /* The tab's history and the keyboard are the app's. A page he clicked into has the keyboard and may move it. */
  for (const name of ["go", "back", "forward"]) fix(History.prototype, name, function () {});
  if (window.Navigation) for (const name of ["back", "forward", "traverseTo"]) fix(Navigation.prototype, name, function () { return {}; });
  const { hasFocus } = Document.prototype;
  const mine = () => apply(hasFocus, document, []);
  const focusing = (on, name) => {
    const real = on && Object.getOwnPropertyDescriptor(on, name);
    if (real) fix(on, name, function (...with_) { if (mine()) return apply(real.value, this, with_); });
  };
  focusing(window, "focus");
  for (const type of ["HTMLElement", "SVGElement", "MathMLElement"]) focusing(window[type] && window[type].prototype, "focus");

  /* The app's address may hold what he looked for, after its #. */
  const base = getter(Node.prototype, "baseURI");
  Object.defineProperty(Node.prototype, "baseURI", { configurable: false, get() {
    const url = base(this);
    let out = "";
    for (let i = 0; url && i < url.length && url[i] !== "#"; i++) out += url[i];
    return url && out;
  } });

  window.addEventListener("error", (e) => {
    if (e.message) tell({ kind: "error", text: text(e.message), line: page === null ? e.lineno || 0 : 0 });
  });
  window.addEventListener("unhandledrejection", (e) => {
    tell({ kind: "error", text: text((e.reason && e.reason.message) || e.reason), line: 0 });
  });
  let marked = "";
  const mark = () => {
    const now = String(window.getSelection() || "").trim().slice(0, 2000);
    if (now !== marked) tell({ kind: "mark", text: marked = now });
  };
  window.addEventListener("pointerdown", () => { marked = ""; });
  for (const name of ["pointerup", "keyup"]) window.addEventListener(name, () => setTimeout(mark, 0));

  window.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.defaultPrevented) tell({ kind: "escape" }); });

  /* A link never leaves by itself. A middle click, or one with a key held, would open a tab whatever the sandbox
     says, so there the browser never gets it. For any other click the page's own handlers go first. An a without an
     address counts too, since a page may give it one while the click is on its way. */
  const { attachShadow } = Element.prototype;
  fix(Element.prototype, "attachShadow", function (how) { return apply(attachShadow, this, [{ ...how, mode: "open" }]); });
  const { preventDefault, stopPropagation, stopImmediatePropagation, composedPath } = Event.prototype;
  const nameOf = getter(Element.prototype, "localName");
  const spaceOf = getter(Element.prototype, "namespaceURI");
  const { getAttributeNS } = Element.prototype;
  const keys = ["ctrlKey", "shiftKey", "metaKey", "altKey"].map((name) => getter(MouseEvent.prototype, name));
  const plain = (e) => {
    try { for (let i = 0; i < 4; i++) if (keys[i](e)) return false; return true; } catch { return false; }
  };
  const linkOf = (e) => {
    const path = apply(composedPath, e, []);
    for (let i = 0; i < path.length; i++) {
      try {
        const name = nameOf(path[i]);
        if (name === "a" || name === "area" || spaceOf(path[i]) === "http://www.w3.org/1998/Math/MathML") return path[i];
      } catch {} /* the document and the window have no name */
    }
    return null;
  };
  const addressOf = (link) => apply(getAttribute, link, ["href"]) ?? apply(getAttributeNS, link, ["http://www.w3.org/1999/xlink", "href"]);
  const follow = (href) => {
    if (href === null) return;
    if (href.startsWith("#")) location.replace("about:srcdoc" + href);
    else if (/^https?:/i.test(href)) tell({ kind: "link", url: href.slice(0, 2000) });
  };
  const settle = (e) => {
    const link = linkOf(e);
    if (link === null || e.defaultPrevented) return;
    const href = addressOf(link);
    if (href === null && spaceOf(link) === XHTML) return;
    apply(preventDefault, e, []);
    let kept = false;
    Object.defineProperty(e, "preventDefault", { value: () => { kept = true; } });
    setTimeout(() => { if (!kept) follow(href); }, 0);
  };
  window.addEventListener("auxclick", (e) => {
    const link = linkOf(e);
    if (link === null) return;
    apply(preventDefault, e, []);
    if (e.button === 1) follow(addressOf(link));
  }, true);
  window.addEventListener("click", (e) => {
    if (!plain(e)) {
      const link = linkOf(e);
      if (link === null) return;
      apply(preventDefault, e, []);
      follow(addressOf(link));
      return;
    }
    Object.defineProperty(e, "stopPropagation", { value: () => { settle(e); apply(stopPropagation, e, []); } });
    Object.defineProperty(e, "stopImmediatePropagation", { value: () => { settle(e); apply(stopImmediatePropagation, e, []); } });
  }, true);
  window.addEventListener("click", (e) => { if (plain(e)) settle(e); });

  document.currentScript.remove();
  if (page !== null) { known = page; apply(write, document, [page]); }
})(PAGE)`.replace("TAMED", JSON.stringify(TAMED)).replace("APART", APART).replace(/\/\*[\s\S]*?\*\//g, "").replace(/\s*\n\s*/g, " ");

const SKIP_DNS = `<meta http-equiv="x-dns-prefetch-control" content="off">`;
const start = (policy: string, style: Style) =>
  `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy}">${SKIP_DNS}<style>${themeCss(style)}</style>`;

/** Whether a browser may fetch from a page's source before the page's policy holds. Chrome does not: it passes
 * web/test/sandbox.py with the page in the source. Any other is taken to, as Firefox does. */
export const readsAhead = (agent: string): boolean => !/Chrome\//.test(agent);

/** The page an artifact runs as. All of what stands in front is one line, so a line in an error is the page's own.
 * `written` keeps the page out of the source: the prelude writes it. No browser counts lines in there
 * from the top of the page, so an error then comes without one. */
export function pageDoc(html: string, style: Style, written = true): string {
  const page = written ? JSON.stringify(tame(html)).replace(/</g, "\\u003c") : "null";
  return `${start(SCRIPTED, style)}<script>${PRELUDE.replace("PAGE", () => page)}</script>${written ? "" : tame(html)}`;
}

/** A page that is only looked at: no script runs in it, so none can write it, and a srcset is no srcset. A link
 * out has no address either: with none to catch the click, it would trade the drawing for an error page. */
export function stillDoc(html: string, style: Style): string {
  const still = tame(html)
    .replace(/\bsrcset(?=\s*=)/gi, "data-srcset")
    .replace(/\bhref(?=\s*=)(?!\s*=\s*["']?\s*(?:#|data:))/gi, "data-href")
    // A drawing may move, but not an address into a link. An entity could hide the name, so only plain ones stay.
    .replace(/\battributeName(?=\s*=)(?!\s*=\s*(["']?)\s*(?![\w-]*:?href\b)[\w-]+(?::[\w-]+)?\s*(?:\1[\s/>]))/gi, "data-attributeName");
  return `${start(QUIET, style)}<style>a[data-href]{color:var(--accent);text-decoration:underline}</style>${still}`;
}

export type FrameNews =
  | { kind: "error"; text: string; line: number }
  | { kind: "link"; url: string }
  | { kind: "mark"; text: string }
  | { kind: "escape" };

/** What the page in `frame` says, or null for anything else. The page can write whatever it likes here, so it
 * is only ever shown or quoted, never obeyed: a link opens after he has seen where it goes. */
export function readFrame(event: { source: unknown; data: unknown }, frame: unknown): FrameNews | null {
  if (!frame || event.source !== frame || !event.data || typeof event.data !== "object") return null;
  const data = event.data as Record<string, unknown>;
  if (data.artifact !== 1) return null;
  if (data.kind === "error" && typeof data.text === "string" && data.text.trim())
    return { kind: "error", text: data.text.trim().slice(0, 500), line: typeof data.line === "number" && data.line > 0 ? Math.floor(data.line) : 0 };
  if (data.kind === "mark" && typeof data.text === "string") return { kind: "mark", text: data.text.trim().slice(0, 2000) };
  if (data.kind === "escape") return { kind: "escape" };
  if (data.kind !== "link" || typeof data.url !== "string" || data.url.length > 2000) return null;
  try {
    const url = new URL(data.url);
    return url.protocol === "https:" || url.protocol === "http:" ? { kind: "link", url: url.href } : null;
  } catch {
    return null;
  }
}

/**
 * Gives the keyboard back when the page in `frame` takes it, which Firefox lets a frame do in many ways. A page that
 * keeps at it is out of sight until he goes to it, with the pointer or with Tab: a hidden frame cannot take it, and an
 * inert one still can. The app cannot see a click in there, so with the pointer over the frame only typing that went on
 * since the pointer last moved tells a theft. On a touch screen nothing does. Returns what stops the watching.
 */
export function keepFocus(frame: HTMLIFrameElement): () => void {
  let last: Element | null = document.activeElement;
  let tabbed = 0;
  let typed = false;
  let over = false; // where the app last saw the pointer: :hover on a frame can lag behind a click
  let times = 0;
  const MOVES = ["pointermove", "pointerdown", "wheel"] as const;
  const saw = (e: FocusEvent) => {
    if (e.target === frame || !(e.target instanceof Element)) return;
    last = e.target;
    tabbed = 0; // his Tab ended here, so what the frame takes from now on he did not give it
  };
  const key = (e: KeyboardEvent) => {
    typed = e.key !== "Tab";
    // A frame keeps the pointer's moves to itself, so while he types it lets them through.
    frame.style.pointerEvents = typed ? "none" : "";
    if (typed) return;
    tabbed = Date.now();
    frame.style.visibility = "";
  };
  const moved = (e: MouseEvent) => {
    // Chrome tells of a move that was none when what lies under the pointer changes.
    if (e.type === "pointermove" && !e.movementX && !e.movementY) return;
    typed = false;
    frame.style.pointerEvents = "";
    const { left, right, top, bottom } = frame.getBoundingClientRect();
    over = e.clientX >= left && e.clientX <= right && e.clientY >= top && e.clientY <= bottom;
    if (over) frame.style.visibility = "";
  };
  const look = () => {
    if (document.activeElement !== frame || Date.now() - tabbed < 1000 || !matchMedia("(hover: hover)").matches) return;
    if (!typed && matchMedia("(any-pointer: coarse)").matches) return; // a finger leaves no trace in the app
    if (!typed && (over || frame.matches(":hover"))) return;
    if (++times > 2) frame.style.visibility = "hidden";
    if (last instanceof HTMLElement && last !== frame && last.isConnected) last.focus({ preventScroll: true });
    if (document.activeElement === frame) frame.blur();
  };
  const left = () => setTimeout(look, 0);
  document.addEventListener("focusin", saw);
  window.addEventListener("keydown", key, true);
  for (const move of MOVES) window.addEventListener(move, moved, { capture: true, passive: true });
  window.addEventListener("blur", left);
  return () => {
    document.removeEventListener("focusin", saw);
    window.removeEventListener("keydown", key, true);
    for (const move of MOVES) window.removeEventListener(move, moved, { capture: true });
    window.removeEventListener("blur", left);
  };
}
