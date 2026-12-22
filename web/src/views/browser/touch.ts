import type { BrowserTouch } from "@diablo/hub";

const KEYS = new Set(["Enter", "Escape", "Tab", "Backspace", "Delete", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight"]);
const HEAD = 230;

/** How large the page is made for the room there is: a narrow window gets the page a phone would. */
export function sizeFor(room: number, tall: number): { width: number; height: number } {
  return { width: Math.round(Math.min(Math.max(room - 24, 340), 1280)), height: Math.round(Math.min(Math.max(tall - HEAD, 420), 900)) };
}

/** What a key he presses over the page does there. Shortcuts of his own browser stay his. */
export function pressed(e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean; isComposing?: boolean }): BrowserTouch | null {
  if (e.ctrlKey || e.metaKey || e.isComposing) return null;
  if (KEYS.has(e.key)) return { do: "key", text: e.key };
  return [...e.key].length === 1 ? { do: "type", text: e.key } : null;
}

/** The month and year a card runs out, from 08/29, 0829 or 08/2029. */
export function until(text: string): { month: number; year: number } | null {
  const found = /^(\d{1,2})\s*[/.-]?\s*(\d{2}|\d{4})$/.exec(text.trim());
  const month = Number(found?.[1]);
  const year = Number(found?.[2]);
  return found && month >= 1 && month <= 12 ? { month, year: year < 100 ? 2000 + year : year } : null;
}

/** What he does, one thing after another in the order he did it. Scrolling that still waits is added up. */
export class TouchLine {
  private waits: BrowserTouch[] = [];
  private work: Promise<void> | null = null;

  constructor(private send: (what: BrowserTouch) => Promise<unknown>) {}

  push(what: BrowserTouch): void {
    const last = this.waits.at(-1);
    if (what.do === "scroll" && last?.do === "scroll") this.waits[this.waits.length - 1] = { ...what, dx: last.dx + what.dx, dy: last.dy + what.dy };
    else this.waits.push(what);
    this.work ??= this.run();
  }

  /** Resolves once all of it arrived, or after `ms`. What has not gone out by then never does. */
  async finish(ms: number): Promise<void> {
    await within(ms, this.work);
    this.waits = [];
  }

  private async run(): Promise<void> {
    for (let next = this.waits.shift(); next; next = this.waits.shift()) await this.send(next).catch(() => undefined);
    this.work = null;
  }
}

/** Waits for something, but no longer than `ms`. */
export function within(ms: number, work: Promise<unknown> | null): Promise<unknown> {
  return Promise.race([Promise.resolve(work).catch(() => undefined), new Promise((resolve) => setTimeout(resolve, ms))]);
}

/** The newer of two looks at the page: they come with every touch and by themselves. */
export function newer<T extends { hold: string; n: number }>(held: T | null, next: T): T {
  return held && held.hold === next.hold && held.n > next.n ? held : next;
}
