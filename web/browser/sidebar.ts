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

    const again = async () => {
      const here = page.url();
      await page.goto("about:blank");
      await page.goto(here, { waitUntil: "domcontentloaded" });
    };

    const unfold = () =>
      page.$$eval(".navgroup-head", (heads) => heads.forEach((head) => head.getAttribute("aria-expanded") === "false" && (head as HTMLElement).click()));

    const fresh = async (width: number, height: number) => {
      await page.close();
      page = await browser.newPage();
      page.setDefaultTimeout(10_000);
      await page.setViewport({ width, height });
      await page.goto(`${HUB}/app/?token=${TOKEN}`);
      await page.waitForSelector(".sidefoot .toggle:not(:disabled)");
      await page.evaluate(() => {
        for (const key of Object.keys(localStorage)) if (key.startsWith("diablo.sidebar")) localStorage.removeItem(key);
      });
      await again();
      await page.waitForSelector(".sidefoot .toggle:not(:disabled)");
    };

    for (const height of [1000, 700]) {
      test(`collapsed, every entry shows its icon and nothing else, ${height} px high`, async () => {
        await open(true, 1000, height);
        const seen = await look(page);
        expect(seen).toMatchObject({ sideways: 0, out: [], offCentre: [], words: 0, unreachable: [] });
        expect(seen.foot).toBeGreaterThan(2);
        expect(seen.entries).toBeGreaterThan(25);
      }, 30_000);

      test(`open, every entry has its words and can be reached, ${height} px high`, async () => {
        await open(false, 1000, height);
        await unfold();
        const seen = await look(page);
        expect(seen).toMatchObject({ sideways: 0, out: [], words: seen.entries, unreachable: [] });
      }, 30_000);
    }

    test("a fresh sidebar shows few entries, and every page is still one click away", async () => {
      await fresh(1440, 900);
      await page.waitForSelector(".navgroup-head");
      const shown = await page.$$eval(".sidebar a, .sidebar button.navgroup-head", (all) => all.filter((el) => el.getBoundingClientRect().width > 0).length);
      expect(shown).toBeLessThanOrEqual(22);
      const before = await page.$$eval(".sidebar .nav-link, .sidebar .sidelink", (all) => all.filter((el) => el.getBoundingClientRect().width > 0).length);
      await unfold();
      const labels = await page.$$eval(".sidebar a.nav-link, .sidebar a.sidelink", (all) => all.map((el) => el.querySelector(".nav-label")!.textContent!.trim()));
      expect(await page.$$eval(".sidebar a.nav-link, .sidebar a.sidelink", (all) => all.filter((el) => el.getBoundingClientRect().width > 0).length)).toBeGreaterThan(before);
      for (const name of ["Approvals", "Tasks", "Memory", "Usage", "Schedules", "Calendars", "Skills", "Connections", "Chat apps", "Browser", "Artifacts", "Calls", "Meetings", "Pictures", "Online", "Group room", "Japanese", "Settings", "Devices", "Character"])
        expect(labels).toContain(name);
    }, 30_000);

    test("opening a page opens its group, and the open groups are remembered", async () => {
      await fresh(1440, 900);
      await page.waitForSelector(".navgroup-head");
      await page.evaluate(() => (location.hash = "#/calls"));
      await page.waitForSelector('.navgroup[data-group="talk"].open');
      expect(await page.$eval('.nav-link[href$="calls"]', (a) => a.classList.contains("on"))).toBe(true);
      await again();
      await page.waitForSelector('.navgroup[data-group="talk"].open');
      await page.click('.navgroup[data-group="talk"] .navgroup-head');
      await page.waitForSelector('.navgroup[data-group="talk"]:not(.open)');
      await page.evaluate(() => (location.hash = "#/s/diablo"));
      await again();
      await page.waitForSelector('.navgroup[data-group="work"]');
      expect(await page.$('.navgroup[data-group="talk"].open')).toBeNull();
    }, 30_000);

    test("with the grouped sidebar off, every page is in the list as before", async () => {
      await fresh(1440, 900);
      await page.evaluate(() => localStorage.setItem("diablo.sidebar.tidy", "off"));
      await again();
      await page.waitForSelector('.sidebar a.nav-link[href="#/calls"]');
      expect(await page.$(".navgroup-head")).toBeNull();
      const labels = await page.$$eval(".sidebar a.nav-link, .sidebar a.sidelink", (all) => all.map((el) => el.querySelector(".nav-label")!.textContent!.trim()));
      for (const name of ["Approvals", "Schedules", "Skills", "Calls", "Japanese", "Usage", "Settings", "Devices", "Character"]) expect(labels).toContain(name);
    }, 30_000);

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
      await unfold();
      const seen = await look(page);
      expect(seen).toMatchObject({ sideways: 0, words: seen.entries });
    }, 30_000);
  });
}
