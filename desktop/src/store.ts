import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { readShortcut, SHORTCUT } from "./shortcut.ts";

export type Bounds = { x?: number; y?: number; width: number; height: number; maximized?: boolean };
/** `shortcut` is "" when he turned it off. */
export type Kept = { hub: string | null; shortcut: string; bounds: Bounds | null };

const number = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function hubIn(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return /^https?:$/.test(url.protocol) && url.origin === value ? value : null;
  } catch {
    return null;
  }
}

function boundsIn(value: unknown): Bounds | null {
  const b = value as Partial<Bounds> | null;
  if (!b || typeof b !== "object" || !number(b.width) || !number(b.height)) return null;
  return { width: b.width, height: b.height, ...(number(b.x) && number(b.y) ? { x: b.x, y: b.y } : {}), ...(b.maximized === true ? { maximized: true } : {}) };
}

export function readKept(text: string): Kept {
  let raw: Record<string, unknown> = {};
  try {
    raw = (JSON.parse(text) as Record<string, unknown> | null) ?? {};
  } catch {}
  return { hub: hubIn(raw.hub), shortcut: raw.shortcut === "" ? "" : (readShortcut(raw.shortcut) ?? SHORTCUT), bounds: boundsIn(raw.bounds) };
}

/** What the app remembers, in one file of its own. The pairing itself stays with the page. */
export class Store {
  #kept: Kept;
  constructor(readonly file: string) {
    let text = "";
    try {
      text = readFileSync(file, "utf8");
    } catch {}
    this.#kept = readKept(text);
  }
  get kept(): Readonly<Kept> {
    return this.#kept;
  }
  save(change: Partial<Kept>): void {
    this.#kept = { ...this.#kept, ...change };
    mkdirSync(dirname(this.file), { recursive: true });
    const part = `${this.file}.part`;
    writeFileSync(part, `${JSON.stringify(this.#kept, null, 2)}\n`);
    renameSync(part, this.file);
  }
}
