import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import puppeteer, { type Browser, type Page } from "puppeteer-core";
import { BROWSERS, HUB, ONLY, startHub, TOKEN } from "./fake";

let stop: (() => Promise<void>) | undefined;

beforeAll(async () => {
  stop = await startHub();
}, 130_000);
afterAll(() => stop?.());

const look = (page: Page) =>
  page.evaluate(async () => {
    await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
    const bar = document.querySelector<HTMLElement>(".sidebar")!;
    const left = bar.getBoundingClientRect().left;
    const shown = (el: Element) => el.getBoundingClientRect().width > 0;
    const entries = [...bar.querySelectorAll<HTMLElement>(".nav-link, .sectionlink, .sidelink, .toggle, .hubline")];
    const out: string[] = [];
    const offCentre: string[] = [];
    const words: string[] = [];
    const unreachable: string[] = [];
    for (const entry of entries) {
      const name = entry.textContent!;
      const icon = entry.querySelector(".icon, .linkdot")!;
      entry.scrollIntoView({ block: "nearest" });
      const box = icon.getBoundingClientRect();
      if (!box.width || box.left < left || box.right > left + bar.clientWidth) out.push(name);
      if (Math.abs((box.left + box.right) / 2 - left - bar.clientWidth / 2) > 1) offCentre.push(name);
      if ([...entry.children].some((part) => part !== icon && !part.matches(".unread, .pulse") && shown(part))) words.push(name);
      const top = document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2);
      if (!top || !entry.contains(top)) unreachable.push(name);
    }
    return { entries: entries.length, foot: bar.querySelectorAll(".sidefoot > *").length, sideways: bar.scrollWidth - bar.clientWidth, out, offCentre, words: words.length, unreachable };
  });

for (const { name, path } of BROWSERS) {
  if (ONLY && ONLY !== name) continue;
  if (!path && process.env.CI) throw new Error(`${name} is missing`);
  describe.skipIf(!path)(name, () => {
    let browser: Browser;
    let page: Page;

    beforeAll(async () => {
      browser = await puppeteer.launch({ browser: name, executablePath: path!, headless: true, args: name === "chrome" ? ["--no-sandbox"] : [], ignoreDefaultArgs: name === "chrome" ? ["--hide-scrollbars"] : [] });
      page = await browser.newPage();
      page.setDefaultTimeout(10_000);
    }, 60_000);
    afterAll(() => browser?.close());

    const open = async (collapsed: boolean, width: number, height: number) => {
      await page.setViewport({ width, height });
      await page.goto(`${HUB}/app/?token=${TOKEN}`);
      await page.waitForSelector(".sidefoot .toggle:not(:disabled)");
      const now = await page.$eval(".shell", (shell) => shell.classList.contains("sidebar-collapsed"));
      if (now !== collapsed) await page.$eval(".collapse-btn", (button) => (button as HTMLElement).click());
      await page.waitForFunction((collapsed) => document.querySelector(".shell")!.classList.contains("sidebar-collapsed") === collapsed, {}, collapsed);
    };

    for (const height of [1000, 700]) {
      test(`collapsed, every entry shows its icon and nothing else, ${height} px high`, async () => {
        await open(true, 1000, height);
        const seen = await look(page);
        expect(seen).toMatchObject({ sideways: 0, out: [], offCentre: [], words: 0, unreachable: [] });
        expect(seen.foot).toBeGreaterThan(5);
      }, 30_000);

      test(`open, every entry has its words and can be reached, ${height} px high`, async () => {
        await open(false, 1000, height);
        const seen = await look(page);
        expect(seen).toMatchObject({ sideways: 0, out: [], words: seen.entries, unreachable: [] });
      }, 30_000);
    }

    test("collapsed, a room with something new keeps its icon in line", async () => {
      await open(true, 1000, 700);
      await page.waitForFunction(() => localStorage.getItem("diablo.read.starts"));
      await fetch(`${HUB}/v1/messages`, { method: "POST", headers: { "X-Diablo-Token": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify({ source: "fleet", role: "assistant", text: "Something new", meta: { section: "workout" } }) });
      await page.waitForSelector(".sectionlink .unread");
      const seen = await look(page);
      expect(seen).toMatchObject({ sideways: 0, out: [], offCentre: [], unreachable: [] });
    }, 30_000);

    test("the drawer of a narrow window keeps its words, collapsed before or not", async () => {
      await open(true, 1000, 700);
      await page.setViewport({ width: 400, height: 700 });
      const seen = await look(page);
      expect(seen).toMatchObject({ sideways: 0, words: seen.entries });
    }, 30_000);
  });
}
