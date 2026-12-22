import type { WebTouch } from "./engine/wire";

/** What he does, one thing after another in the order he did it. Scrolling that still waits is added up. */
export class TouchLine {
  private waits: WebTouch[] = [];
  private work: Promise<void> | null = null;

  constructor(private send: (what: WebTouch) => Promise<unknown>) {}

  push(what: WebTouch): void {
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
