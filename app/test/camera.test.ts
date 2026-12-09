import { describe, expect, test } from "bun:test";

import { aspect, base64, chip, fit, Parts, readVision, why } from "../src/cameraState";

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
    expect(why({ state: "off", on: false })).toBe("off");
  });
});

const enc = new TextEncoder();

function part(body: Uint8Array, extra = ""): Uint8Array {
  const head = enc.encode(`--diablo-frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${body.length}\r\n${extra}\r\n`);
  const out = new Uint8Array(head.length + body.length + 2);
  out.set(head, 0);
  out.set(body, head.length);
  out.set(enc.encode("\r\n"), head.length + body.length);
  return out;
}

describe("camera stream", () => {
  test("cuts parts out whatever the chunk edges, by length", () => {
    const tricky = new Uint8Array([0xff, 0xd8, 45, 45, 13, 10, 13, 10, 0xff, 0xd9]);
    const one = part(new Uint8Array([0xff, 0xd8, 1, 0xff, 0xd9]), "X-Camera-Frame: 7\r\nX-Vision: {\"people\":[]}\r\n");
    const all = new Uint8Array([...one, ...part(tricky), ...part(new Uint8Array([9, 9, 9])).slice(0, 20)]);
    for (const size of [1, 3, 7, 64, all.length]) {
      const parts = new Parts();
      const got = [];
      for (let i = 0; i < all.length; i += size) got.push(...parts.push(all.slice(i, i + size)));
      expect(got.map((p) => Array.from(p.body))).toEqual([[0xff, 0xd8, 1, 0xff, 0xd9], Array.from(tricky)]);
      expect(got[0].headers["x-camera-frame"]).toBe("7");
      expect(got[0].headers["x-vision"]).toBe('{"people":[]}');
    }
  });

  test("base64 matches the platform's", () => {
    for (const n of [0, 1, 2, 3, 4, 5, 9000, 20000]) {
      const bytes = new Uint8Array(n).map((_, i) => (i * 37) % 256);
      expect(base64(bytes)).toBe(Buffer.from(bytes).toString("base64"));
    }
  });

  test("reads what the detector saw, or nothing", () => {
    const v = readVision('{"seq":3,"t":1,"people":[{"id":1,"box":[0,0,1,1],"score":0.9,"keypoints":[],"gestures":["wave_left"]}],"gestures":[{"person":1,"name":"wave_left"}]}');
    expect(v?.people[0].gestures).toEqual(["wave_left"]);
    expect(v?.objects).toEqual([]);
    expect(readVision(undefined)).toBeNull();
    expect(readVision("nonsense")).toBeNull();
    expect(readVision('{"seq":1}')).toBeNull();
    const odd = readVision('{"seq":2,"size":[540,960],"people":[{"id":1,"box":[0,0,1,1]},null,{"id":2,"box":[0,0,1,1],"keypoints":[[0.5,0.5,0.9]],"gestures":[]}],"objects":[{"label":"cup"},{"label":"cup","box":[0,0,1,1]}]}');
    expect(odd?.people.map((p) => p.id)).toEqual([2]);
    expect(odd?.objects.length).toBe(1);
    expect(odd?.size).toEqual([540, 960]);
  });

  test("one chip per person, a wave first", () => {
    expect(chip(["hand_up_left", "wave_left"])).toBe("wave_left");
    expect(chip(["hand_up_left", "hand_up_right", "both_hands_up"])).toBe("both_hands_up");
    expect(chip(["hand_up_right"])).toBe("hand_up_right");
    expect(chip([])).toBeNull();
  });
});
