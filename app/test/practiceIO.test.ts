import { describe, expect, test } from "bun:test";

import { Endpoint } from "../src/endpoint";
import { effective, hearing, IO_OFF, mayListen, MIC_OFF, mic, readIo, toggled, toSay, writeIo, type Mic } from "../src/practiceIO";
import { encodeWav, resample, rms } from "../src/wav";

const BOTH = { hear: true, say: true };

describe("the Listening, Speaking and Hands free toggles", () => {
  test("Listening and Speaking start off and Hands free starts on, and each one flips on its own", () => {
    expect(IO_OFF).toEqual({ listening: false, speaking: false, handsFree: true });
    expect(toggled(IO_OFF, "listening")).toEqual({ listening: true, speaking: false, handsFree: true });
    expect(toggled(IO_OFF, "speaking")).toEqual({ listening: false, speaking: true, handsFree: true });
    expect(toggled(IO_OFF, "handsFree")).toEqual({ listening: false, speaking: false, handsFree: false });
  });

  test("all eight combinations are kept and read back", () => {
    for (const listening of [false, true]) {
      for (const speaking of [false, true]) {
        for (const handsFree of [false, true]) {
          expect(readIo(writeIo({ listening, speaking, handsFree }))).toEqual({ listening, speaking, handsFree });
        }
      }
    }
  });

  test("a keep from before Hands free existed reads as Hands free on", () => {
    expect(readIo('{"listening":true,"speaking":true}')).toEqual({ listening: true, speaking: true, handsFree: true });
  });

  test("a broken or empty keep reads as the defaults", () => {
    expect(readIo(null)).toEqual(IO_OFF);
    expect(readIo("{nope")).toEqual(IO_OFF);
    expect(readIo('{"listening":"yes"}')).toEqual(IO_OFF);
  });

  test("a toggle for what the device cannot do is off whatever was kept", () => {
    const both = { listening: true, speaking: true, handsFree: true };
    expect(effective(both, BOTH)).toEqual(both);
    expect(effective(both, { hear: false, say: true })).toEqual({ listening: true, speaking: false, handsFree: true });
    expect(effective(both, { hear: true, say: false })).toEqual({ listening: false, speaking: true, handsFree: true });
  });

  test("the coach is only said when listening is on, and an empty reply is never said", () => {
    const on = { listening: true, speaking: false, handsFree: true };
    expect(toSay(on, BOTH, "  Just so.\n  What is 水? ")).toBe("Just so. What is 水?");
    expect(toSay(on, BOTH, "   ")).toBeNull();
    expect(toSay({ listening: false, speaking: true, handsFree: true }, BOTH, "Just so.")).toBeNull();
    expect(toSay(on, { hear: true, say: false }, "Just so.")).toBeNull();
  });
});

describe("the microphone", () => {
  const ready: Mic = { phase: "ready" };

  test("speaking off means no microphone, on means ready, whatever it was doing", () => {
    expect(mic(MIC_OFF, { kind: "speaking", on: true })).toEqual(ready);
    expect(mic({ phase: "listening", heard: "a" }, { kind: "speaking", on: false })).toEqual(MIC_OFF);
    expect(mic(ready, { kind: "speaking", on: true })).toEqual(ready);
  });

  test("a tap asks for the microphone, and a yes starts listening", () => {
    const asking = mic(ready, { kind: "tap" });
    expect(asking).toEqual({ phase: "asking" });
    expect(mic(asking, { kind: "permission", answer: "yes" })).toEqual({ phase: "listening", heard: "" });
  });

  test("a refusal is shown, a lasting one says so, and a tap on it asks again", () => {
    const asking = mic(ready, { kind: "tap" });
    expect(mic(asking, { kind: "permission", answer: "no" })).toEqual({ phase: "refused", always: false });
    const forever = mic(asking, { kind: "permission", answer: "never" });
    expect(forever).toEqual({ phase: "refused", always: true });
    expect(mic(forever, { kind: "tap" })).toEqual({ phase: "asking" });
  });

  test("no microphone, or a browser that blocks it, is its own state that a tap does not leave", () => {
    const asking = mic(ready, { kind: "tap" });
    const none = mic(asking, { kind: "permission", answer: "none" });
    expect(none).toEqual({ phase: "unavailable", why: "device" });
    expect(mic(asking, { kind: "permission", answer: "insecure" })).toEqual({ phase: "unavailable", why: "browser" });
    expect(mic(none, { kind: "tap" })).toBe(none);
    expect(mic(none, { kind: "stop" })).toBe(none);
  });

  test("words show while he talks, a tap sends them, and the end brings it back to ready", () => {
    let m: Mic = { phase: "listening", heard: "" };
    m = mic(m, { kind: "heard", phase: "listening", text: "mizu o" });
    expect(m).toEqual({ phase: "listening", heard: "mizu o" });
    m = mic(m, { kind: "tap" });
    expect(m).toEqual({ phase: "thinking", heard: "mizu o" });
    expect(mic(m, { kind: "tap" })).toBe(m);
    expect(mic(m, { kind: "finished" })).toEqual(ready);
  });

  test("a late word from a microphone that is closed changes nothing", () => {
    expect(mic(ready, { kind: "heard", phase: "listening", text: "x" })).toBe(ready);
    expect(mic(MIC_OFF, { kind: "permission", answer: "yes" })).toBe(MIC_OFF);
  });

  test("it never starts while the coach is talking, so the coach is not heard as the answer", () => {
    expect(mayListen(ready, true)).toBe(false);
    expect(mayListen(ready, false)).toBe(true);
    expect(mayListen({ phase: "listening", heard: "" }, false)).toBe(false);
    expect(hearing({ phase: "asking" })).toBe(true);
    expect(hearing(ready)).toBe(false);
  });
});

describe("when his answer is over", () => {
  const room = () => {
    const end = new Endpoint();
    for (let t = 0; t < 200; t += 20) end.frame(0.001, 20);
    return end;
  };
  const run = (end: Endpoint, ms: number, level: number) => {
    let step = end.frame(level, 20);
    for (let t = 20; t < ms && step === "go"; t += 20) step = end.frame(level, 20);
    return step;
  };

  test("a pause of two seconds in the middle of an answer does not end it", () => {
    const end = room();
    expect(run(end, 600, 0.2)).toBe("go");
    expect(run(end, 2000, 0.001)).toBe("go");
    expect(run(end, 600, 0.2)).toBe("go");
    expect(end.spoke).toBe(true);
  });

  test("a long quiet after he spoke ends it", () => {
    const end = room();
    run(end, 600, 0.2);
    expect(run(end, 4000, 0.001)).toBe("done");
  });

  test("never speaking is unheard, and a click is not speech", () => {
    const end = room();
    end.frame(0.3, 20);
    expect(run(end, 10_000, 0.001)).toBe("unheard");
    expect(end.spoke).toBe(false);
  });
});

describe("the recording for the hub", () => {
  test("it is a 16 kHz mono 16 bit wav with the samples in it", () => {
    const wav = encodeWav([new Float32Array([0, 0.5, -0.5, 1])]);
    const view = new DataView(wav);
    expect(String.fromCharCode(...new Uint8Array(wav, 0, 4))).toBe("RIFF");
    expect(String.fromCharCode(...new Uint8Array(wav, 8, 4))).toBe("WAVE");
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint16(22, true)).toBe(1);
    expect(view.getUint16(34, true)).toBe(16);
    expect(view.getUint32(40, true)).toBe(8);
    expect(view.getInt16(46, true)).toBe(16383);
    expect(wav.byteLength).toBe(52);
  });

  test("a recording at a higher rate is averaged down, and a lower one is kept", () => {
    const down = resample(new Float32Array(48000).fill(0.5), 48000);
    expect(down.length).toBe(16000);
    expect(down[10]).toBeCloseTo(0.5);
    const small = new Float32Array(10);
    expect(resample(small, 8000)).toBe(small);
    expect(rms(new Float32Array([1, -1, 1, -1]))).toBe(1);
    expect(rms(new Float32Array(0))).toBe(0);
  });
});
