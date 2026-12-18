import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import { practiceSection } from "../src/pages";
import { FakeHub, section, until } from "./fakehub";

const open: { hub: FakeHub; engine: Engine }[] = [];
afterEach(async () => {
  for (const { hub, engine } of open.splice(0)) {
    await engine.stop();
    hub.stop();
  }
});

function pair(hub = new FakeHub()) {
  const engine = new Engine({ disk: memoryDisk(), secrets: memorySecrets("tok-known"), fetch: (input, init) => fetch(input, init), hubs: [hub.base], deviceName: "Test phone", source: "phone", pollMs: 60_000, retryMs: 40, streamRetryMs: 40, pingS: 5, speakMs: 60 });
  open.push({ hub, engine });
  return { hub, engine };
}

const words = (e: Engine, id: string) => (e.state.conversations[id] ?? []).map((l) => l.text);

describe("a question about Japanese", () => {
  test("goes to the Japanese room, and to Home on a hub that has none", () => {
    expect(practiceSection([section("diablo", "Diablo", 0), section("japanese", "Japanese", 1)])).toBe("japanese");
    expect(practiceSection([section("diablo", "Diablo", 0), section("home", "Home", 1)])).toBe("home");
    expect(practiceSection([{ ...section("japanese", "Japanese", 1), deleted: true }])).toBe("home");
    expect(practiceSection([])).toBe("home");
  });

  for (const practising of [false, true])
    test(`and its answer both land in the talk the page shows, ${practising ? "with a practice going" : "with none"}`, async () => {
      const { hub, engine } = pair();
      await engine.start();
      await until(() => engine.state.link === "online" && engine.state.sections.length > 0);
      if (practising) await engine.startPractice("diablo");
      const shown = practiceSection(engine.state.sections);
      await engine.send("When is は used?", shown, undefined, undefined, ["Japanese", "天気"]);
      await until(() => words(engine, shown).length === 2);
      expect(words(engine, shown)).toEqual(["When is は used?", "Heard: When is は used?"]);
      expect(words(engine, MAIN)).not.toContain("When is は used?");
      expect(hub.places).toEqual([["Japanese", "天気"]]);
      if (practising) expect(hub.coach.lines.filter((l) => l.role === "user")).toEqual([]);
    });

  test("a practice settings change makes every room read practice again, since the hub says nothing of it", async () => {
    const { engine } = pair();
    await engine.start();
    await until(() => engine.state.link === "online");
    const before = engine.state.practiceTick;
    expect(await engine.setPracticeSettings({ language: "ja" })).toBeTruthy();
    expect(engine.state.practiceTick).toBe(before + 1);
  });

  test("never takes him off the practice page, where its answer shows", async () => {
    const page = await Bun.file(new URL("../app/practice.tsx", import.meta.url)).text();
    expect(page).not.toContain("openTalk");
    // The one page it opens is its own settings, from their button.
    expect(page.replace('router.push("/practice-settings")', "")).not.toMatch(/router\.(push|navigate)/);
    expect(page).toMatch(/<RoomTalk section=\{section\}/);
    expect(page).toMatch(/<Composer section=\{section\}/);
  });
});
