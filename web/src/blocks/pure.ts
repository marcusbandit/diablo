export type DiffLine = { kind: "add" | "del" | "hunk" | "meta" | "ctx"; text: string };

export function diffLines(diff: string): DiffLine[] {
  return diff
    .replace(/\n$/, "")
    .split("\n")
    .map((text) => {
      if (/^(\+\+\+|---|diff --git|index )/.test(text)) return { kind: "meta", text };
      if (text.startsWith("@@")) return { kind: "hunk", text };
      if (text.startsWith("+")) return { kind: "add", text };
      if (text.startsWith("-")) return { kind: "del", text };
      return { kind: "ctx", text };
    });
}

const THEME_VARS = ["bg", "raised", "sunken", "ink", "muted", "faint", "line", "accent", "ok", "warn", "fail"];

/**
 * The page an html block draws, with the app's colours as CSS variables first. It goes into an
 * iframe with sandbox="", so it runs no script and loads nothing, and a CSP says so twice. The
 * CSP goes in front of everything the page brings, never at a place found inside it.
 */
export function sandboxDoc(html: string, style: { getPropertyValue(name: string): string }): string {
  const vars = THEME_VARS.map((name) => `--${name}:${style.getPropertyValue(`--${name}`).trim() || "initial"};`).join("");
  return (
    `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; font-src data:">` +
    `<style>:root{${vars}--font-sans:"Source Sans 3",system-ui,sans-serif;--font-mono:ui-monospace,monospace;color-scheme:light dark}` +
    `html,body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font-sans)}</style>${html}`
  );
}

/** A page of its own around a sandboxed one. A tab has no sandbox and the app's origin, and no CSP stops
 * a page from sending the tab elsewhere, so the page stays in a frame there too. */
export function tabDoc(doc: string, title: string): string {
  const plain = (text: string) => text.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
  return (
    `<!doctype html><meta charset="utf-8"><title>${plain(title)}</title>` +
    `<style>html,body{margin:0;height:100%}iframe{display:block;width:100%;height:100%;border:0}</style>` +
    `<iframe sandbox="" title="${plain(title)}" srcdoc="${plain(doc)}"></iframe>`
  );
}

/** A converter's rate as a number, or null when it is not one plain number. "17,250" could be either
 * seventeen or seventeen thousand, so it is null too. */
export function plainRate(text: string): number | null {
  if (!/^\d+(?:[.,]\d+)?$/.test(text.trim()) || /^[1-9]\d{0,2},\d{3}$/.test(text.trim())) return null;
  const rate = Number(text.trim().replace(",", "."));
  return rate > 0 ? rate : null;
}

/** What an amount he typed comes to at a rate, "" while it is no number. */
export function converted(text: string, rate: number): string {
  const plain = text.trim();
  const amount = Number(/^[1-9]\d{0,2}(,\d{3})+(\.\d*)?$/.test(plain) ? plain.replace(/,/g, "") : plain.replace(",", "."));
  if (!text.trim() || !Number.isFinite(amount)) return "";
  const out = amount * rate;
  return String(Number(Math.abs(out) >= 1 ? out.toFixed(2) : out.toPrecision(3)));
}
