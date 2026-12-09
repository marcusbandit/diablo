import { describe, expect, test } from "bun:test";

import { aspect, fit, why } from "../src/cameraState";

describe("camera picture", () => {
  test("reads the aspect from the size, 16:9 when it cannot", () => {
    expect(aspect("1280x720")).toBeCloseTo(16 / 9);
    expect(aspect("640x480")).toBeCloseTo(4 / 3);
    expect(aspect(undefined)).toBeCloseTo(16 / 9);
    expect(aspect("0x0")).toBeCloseTo(16 / 9);
  });

  test("fits the largest box of that aspect", () => {
    expect(fit(400, 800, 16 / 9)).toEqual({ width: 400, height: 225 });
    expect(fit(1600, 450, 16 / 9)).toEqual({ width: 800, height: 450 });
    expect(fit(320, 0, 2)).toEqual({ width: 320, height: 160 });
  });

  test("says why there is no picture", () => {
    expect(why(null)).toBe("hub");
    expect(why({ state: "away" })).toBe("away");
    expect(why({ state: "no_camera" })).toBe("unplugged");
    expect(why({ state: "failed" })).toBe("failed");
    expect(why({ state: "starting" })).toBe("waking");
  });
});
