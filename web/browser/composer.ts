import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import puppeteer, { type Browser, type Page } from "puppeteer-core";

const REPO = join(import.meta.dir, "../..");
const TOKEN = "fake-hub-master-token-0123456789abcdef";
const ONLY = process.env.BROWSER_ONLY;
const PORT = Number(process.env.FAKE_HUB_PORT ?? 8797);
const HUB = `http://127.0.0.1:${PORT}`;
const FIELD = ".composer textarea";
const BROWSERS = [
  { name: "firefox", path: process.env.FIREFOX_BIN ?? Bun.which("firefox") },
  { name: "chrome", path: process.env.CHROME_BIN ?? Bun.which("google-chrome-stable") ?? Bun.which("google-chrome") ?? Bun.which("chromium") },
] as const;

const data = mkdtempSync(join(tmpdir(), "diablo-composer-"));
let hub: Bun.Subprocess;

const set = (id: string, value: string) =>
  fetch(`${HUB}/v1/settings/${id}`, { method: "PUT", headers: { "X-Diablo-Token": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify({ value }) });

beforeAll(async () => {
  hub = Bun.spawn(
    ["uv", "run", "-q", "--no-project", "--with-requirements", "hub/requirements.txt", "web/dev/fakehub.py", "--port", String(PORT), "--data", data],
    { cwd: REPO, stdout: "ignore", stderr: "ignore" },
  );
  for (let i = 0; i < 600; i++) {
    if (await fetch(`${HUB}/v1/health`).then((r) => r.ok, () => false)) return;
    await Bun.sleep(200);
  }
  throw new Error("the fake hub did not start");
}, 130_000);

afterAll(async () => {
  hub?.kill();
  await hub?.exited;
  rmSync(data, { recursive: true, force: true });
});

type Clip = { text?: string; files?: { name: string; type: string; bytes?: number }[] };

const paste = (page: Page, clip: Clip, at = FIELD) =>
  page.evaluate(
    async (clip, at) => {
      const brought = new DataTransfer();
      if (clip.text) brought.setData("text/plain", clip.text);
      for (const f of clip.files ?? []) {
        const canvas = new OffscreenCanvas(60, 40);
        canvas.getContext("2d")!.fillRect(0, 0, 60, 40);
        const body = f.bytes === undefined ? await canvas.convertToBlob() : new Uint8Array(f.bytes);
        brought.items.add(new File([body], f.name, { type: f.type }));
      }
      const event = new ClipboardEvent("paste", { bubbles: true, cancelable: true });
      Object.defineProperty(event, "clipboardData", { value: brought });
      document.querySelector(at)!.dispatchEvent(event);
      return event.defaultPrevented;
    },
    clip as never,
    at,
  );

const PICTURE = { name: "image.png", type: "image/png" };

const look = (page: Page) =>
  page.evaluate(async () => {
    await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
    const field = document.querySelector<HTMLTextAreaElement>(".composer textarea")!;
    const stream = document.querySelector(".stream")!;
    return {
      height: Math.round(field.getBoundingClientRect().height),
      scrolls: field.scrollHeight > field.clientHeight + 1,
      below: Math.round(field.scrollHeight - field.scrollTop - field.clientHeight),
      text: field.value,
      focused: document.activeElement === field,
      window: innerHeight,
      list: stream.clientHeight,
      fromBottom: Math.round(stream.scrollHeight - stream.scrollTop - stream.clientHeight),
      files: document.querySelectorAll(".tray-file.ready").length,
      thumbs: document.querySelectorAll(".tray-file.ready img").length,
    };
  });

const files = (page: Page, n: number) => page.waitForFunction((n) => document.querySelectorAll(".tray-file.ready").length === n && document.querySelectorAll(".tray-file").length === n, {}, n);

async function newLine(page: Page) {
  await page.keyboard.down("Shift");
  await page.keyboard.press("Enter");
  await page.keyboard.up("Shift");
}

async function empty(page: Page) {
  await page.focus(FIELD);
  await page.$eval(FIELD, (el) => (el as HTMLTextAreaElement).select());
  await page.keyboard.press("Backspace");
}

for (const { name, path } of BROWSERS) {
  if (ONLY && ONLY !== name) continue;
  if (!path && process.env.CI) throw new Error(`${name} is missing`);
  describe.skipIf(!path)(name, () => {
    let browser: Browser;
    let page: Page;

    const open = async () => {
      await page.goto(`${HUB}/app/?token=${TOKEN}`);
      await page.waitForSelector(".msg");
      await page.waitForSelector(FIELD);
      await empty(page);
    };

    beforeAll(async () => {
      browser = await puppeteer.launch({
        browser: name,
        executablePath: path!,
        headless: true,
        args: name === "chrome" ? ["--no-sandbox"] : [],
      });
      page = await browser.newPage();
      page.setDefaultTimeout(10_000);
      await page.setViewport({ width: 1440, height: 900 });
      await open();
    }, 60_000);
    afterAll(() => browser?.close());

    test("pasted pictures wait with a thumbnail, one can go, and the rest reach the hub", async () => {
      expect(await paste(page, { files: [PICTURE] })).toBe(true);
      expect(await paste(page, { files: [PICTURE, { ...PICTURE, name: "second.png" }] })).toBe(true);
      await files(page, 3);
      await page.waitForFunction(() => document.querySelectorAll(".tray-file img").length === 3);
      await page.click('.tray-file button[aria-label="Remove second.png"]');
      await files(page, 2);
      await page.focus(FIELD);
      await page.keyboard.type("What are these");
      await page.keyboard.press("Enter");
      await page.waitForFunction(() => [...document.querySelectorAll(".msg.user:not(.pending)")].at(-1)?.textContent?.includes("What are these"));
      await page.waitForFunction(() => [...document.querySelectorAll(".msg.user:not(.pending)")].at(-1)!.querySelectorAll(".sentpic img").length === 2);
      expect(await look(page)).toMatchObject({ text: "", files: 0 });
    }, 30_000);

    test("a picture goes without a word, pasted while the focus is on the page", async () => {
      await paste(page, { files: [PICTURE] }, "body");
      await files(page, 1);
      const before = await page.$$eval(".msg.user:not(.pending)", (all) => all.length);
      await page.focus(FIELD);
      await page.keyboard.press("Enter");
      await page.waitForFunction((n) => document.querySelectorAll(".msg.user:not(.pending)").length > n, {}, before);
      await page.waitForFunction(() => [...document.querySelectorAll(".msg.user:not(.pending)")].at(-1)!.querySelectorAll(".sentpic img").length === 1);
    }, 30_000);

    test("copied words stay words, a picture beside its own address is a picture", async () => {
      expect(await paste(page, { text: "plain words" })).toBe(false);
      expect(await paste(page, { text: "cell A\tcell B", files: [PICTURE] })).toBe(false);
      expect(await page.$(".tray-file")).toBeNull();
      expect(await paste(page, { text: "https://example.com/chart.png", files: [PICTURE] })).toBe(true);
      await files(page, 1);
      await page.click(".tray-file button:last-child");
      expect(await page.$(".tray-file")).toBeNull();
    }, 30_000);

    test("a file dropped on the conversation is attached", async () => {
      await page.evaluate(() => {
        const brought = new DataTransfer();
        brought.items.add(new File(["made up"], "notes.txt", { type: "text/plain" }));
        const drag = (kind: string, at: Element) => at.dispatchEvent(new DragEvent(kind, { dataTransfer: brought, bubbles: true, cancelable: true }));
        drag("dragenter", document.querySelector(".stream")!);
        setTimeout(() => drag("drop", document.querySelector(".dropzone")!), 100);
      });
      await files(page, 1);
      expect(await page.$(".dropzone")).toBeNull();
      await page.click(".tray-file button:last-child");
    }, 30_000);

    test("what cannot go is named, and the words stay", async () => {
      await empty(page);
      await page.keyboard.type("Keep this");
      await paste(page, { files: [{ name: "scan.tiff", type: "image/tiff" }, { name: "huge.png", type: "image/png", bytes: 20 * 1024 * 1024 + 1 }] });
      await page.waitForFunction(() => document.querySelector(".toast.fail"));
      const said = await page.$$eval(".toast.fail", (all) => all.map((t) => t.textContent).join("; "));
      expect(said).toContain("scan.tiff");
      expect(said).toContain("huge.png");
      expect(await page.$(".tray-file")).toBeNull();

      await page.evaluate(() => {
        const real = window.fetch;
        window.fetch = (at, how) => {
          if (!String(at).includes("/v1/files")) return real(at, how);
          window.fetch = real;
          return Promise.reject(new TypeError("offline"));
        };
      });
      await paste(page, { files: [PICTURE] });
      await page.waitForSelector(".tray-file.failed");
      await page.focus(FIELD);
      await page.keyboard.press("Enter");
      expect(await look(page)).toMatchObject({ text: "Keep this" });
      await page.click('.tray-file [aria-label="Retry upload"]');
      await files(page, 1);
      await page.click(".tray-file button:last-child");
      await empty(page);
    }, 30_000);

    test("the field grows with its text, stops at its share, and the list stays at the bottom", async () => {
      const one = await look(page);
      expect(one.height).toBeLessThan(40);
      let last = one.height;
      for (let i = 0; i < 4; i++) {
        await page.keyboard.type("line");
        await newLine(page);
        const now = await look(page);
        expect(now.height).toBeGreaterThan(last);
        expect(now.scrolls).toBe(false);
        expect(Math.abs(now.fromBottom)).toBeLessThanOrEqual(1);
        last = now.height;
      }
      for (let i = 0; i < 20; i++) await newLine(page);
      const full = await look(page);
      expect(full.height).toBeLessThanOrEqual(Math.ceil(full.window * 0.36));
      expect(full.height).toBeGreaterThan(full.window * 0.3);
      expect(full.scrolls).toBe(true);
      expect(full.below).toBeLessThanOrEqual(8);
      expect(full.list).toBeGreaterThan(full.window * 0.3);
      expect(Math.abs(full.fromBottom)).toBeLessThanOrEqual(1);

      for (let i = 0; i < 22; i++) await page.keyboard.press("Backspace");
      const less = await look(page);
      expect(less.height).toBeLessThan(full.height);
      expect(less.scrolls).toBe(false);
      await empty(page);
      expect((await look(page)).height).toBe(one.height);
    }, 30_000);

    test("a long text put in at once fills the field and shows its end", async () => {
      await page.evaluate(() => document.execCommand("insertText", false, Array.from({ length: 60 }, (_, i) => `line ${i}`).join("\n")));
      await page.waitForFunction(() => document.querySelector(".composer textarea")!.clientHeight > innerHeight * 0.3);
      expect((await look(page)).below).toBeLessThanOrEqual(8);
      await empty(page);
    }, 30_000);

    test("wrapped lines count, a narrower window too, and sending takes it back to one line", async () => {
      const one = (await look(page)).height;
      await page.keyboard.type("words that go on until they have to wrap ".repeat(6));
      const wide = await look(page);
      expect(wide.height).toBeGreaterThan(one);
      await page.setViewport({ width: 420, height: 900 });
      await page.waitForFunction((h) => document.querySelector(".composer textarea")!.getBoundingClientRect().height > h, {}, wide.height);
      for (const width of [760, 610, 500, 460, 420, 400, 380, 360]) {
        await page.setViewport({ width, height: 900 });
        expect({ width, scrolls: (await look(page)).scrolls }).toEqual({ width, scrolls: false });
      }
      await page.setViewport({ width: 1440, height: 900 });
      await page.waitForFunction((h) => Math.round(document.querySelector(".composer textarea")!.getBoundingClientRect().height) === h, {}, wide.height);
      await page.keyboard.press("Enter");
      await page.waitForFunction((h) => Math.round(document.querySelector(".composer textarea")!.getBoundingClientRect().height) === h, {}, one);
      expect(await look(page)).toMatchObject({ text: "", focused: true });
    }, 30_000);

    test("files of a line he has not sent stay behind when he edits another", async () => {
      await paste(page, { files: [PICTURE] });
      await files(page, 1);
      await page.keyboard.type("Not sent yet");
      await page.waitForFunction(() => {
        const edit = [...document.querySelectorAll<HTMLButtonElement>('.msg.user [aria-label="Edit"]')].at(-1);
        if (!edit || edit.disabled) return false;
        edit.click();
        return true;
      });
      await page.waitForSelector(".target");
      expect(await page.$(".tray-file")).toBeNull();
      await paste(page, { files: [PICTURE, PICTURE] });
      await files(page, 2);
      await page.focus(FIELD);
      await page.keyboard.press("Escape");
      await files(page, 1);
      expect(await look(page)).toMatchObject({ text: "Not sent yet" });
      await page.click(".tray-file button:last-child");
      await empty(page);
    }, 30_000);

    test("a file taken away while it uploads leaves room for the next", async () => {
      await page.evaluate(() => {
        const real = window.fetch;
        let held = 0;
        window.fetch = (at, how) => {
          if (!String(at).includes("/v1/files") || ++held > 2) return real(at, how);
          return new Promise((_, fail) => how!.signal!.addEventListener("abort", () => fail(new DOMException("stopped", "AbortError"))));
        };
      });
      await paste(page, { files: [PICTURE, PICTURE] });
      await page.waitForFunction(() => document.querySelectorAll(".tray-file.uploading").length === 2);
      await page.click(".tray-file button:last-child");
      await page.click(".tray-file button:last-child");
      await paste(page, { files: [PICTURE] });
      await files(page, 1);
      await page.click(".tray-file button:last-child");
    }, 30_000);

    test("switched off on the hub, there is no paperclip and a paste is the browser's own", async () => {
      expect((await set("components.attachments", "off")).ok).toBe(true);
      try {
        await open();
        await page.waitForFunction(() => !document.querySelector('[aria-label="Attach files"]'));
        expect(await paste(page, { files: [PICTURE] })).toBe(false);
        expect(await page.$(".tray-file")).toBeNull();
      } finally {
        await set("components.attachments", "on");
      }
    }, 30_000);
  });
}
