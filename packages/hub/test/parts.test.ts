import { expect, test } from "bun:test";
import { StreamParts } from "../src";

const picture = new Uint8Array([255, 216, 13, 10, 13, 10, 0, 255, 217]);
const head = (length: number) => new TextEncoder().encode(`--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${length}\r\n\r\n`);
const stream = new Uint8Array([...head(picture.length), ...picture, 13, 10, ...head(2), 1, 2, 13, 10]);

test("parts come out whole wherever the stream is cut", () => {
  for (const size of [1, 7, 60, stream.length]) {
    const parts = new StreamParts();
    const got = [];
    for (let at = 0; at < stream.length; at += size) got.push(...parts.push(stream.slice(at, at + size)));
    expect(got.map((part) => [...part.body])).toEqual([[...picture], [1, 2]]);
    expect(got[0].headers["content-type"]).toBe("image/jpeg");
  }
});
