import { describe, expect, test } from "bun:test";

import { drawnWords, dropped, voiceName, written } from "../src/cues";

const voice = { engine: "fish", model: "s3-pro", cues: true, text: "[calm] Off, sir." };
const reply = { text: "Off, sir. See [1].", expressive: "[calm] Off, <soft>sir</soft>. See [1].", voice };

describe("a reply's two versions", () => {
  test("off shows the normal text, on the cues set as code", () => {
    expect(drawnWords(reply, false)).toBe("Off, sir. See [1].");
    expect(drawnWords(reply, true)).toBe("`[calm]` Off, `<soft>`sir`</soft>`. See [1].");
  });

  test("cues that touch each other or code still read as written", () => {
    expect(drawnWords({ text: "Hi", expressive: "[happy][break] Hi" }, true)).toBe("`[happy][break]` Hi");
    expect(drawnWords({ text: "Run `ls` now", expressive: "Run <soft>`ls`</soft> now" }, true)).toBe(
      "Run `<soft>`\u200b`ls`\u200b`</soft>` now",
    );
  });

  test("copying takes the cues as they were written", () => {
    expect(written(reply, true)).toBe("[calm] Off, <soft>sir</soft>. See [1].");
    expect(written(reply, false)).toBe("Off, sir. See [1].");
  });

  test("a reply from before the cues shows as ever", () => {
    for (const on of [true, false]) {
      expect(drawnWords({ text: "Hello." }, on)).toBe("Hello.");
      expect(drawnWords({ text: "Hello.", expressive: null }, on)).toBe("Hello.");
    }
    expect(voiceName(null)).toBe("");
    expect(dropped({ text: "Hello.", voice: { ...voice, cues: false } })).toBe(false);
  });

  test("the voice is named, and a backup voice says it dropped the cues", () => {
    expect(voiceName(voice)).toBe("Fish s3-pro");
    expect(voiceName({ ...voice, engine: "kokoro", model: "kokoro-v1.0" })).toBe("Kokoro");
    expect(dropped(reply)).toBe(false);
    expect(dropped({ ...reply, voice: { ...voice, engine: "kokoro", cues: false } })).toBe(true);
  });
});
