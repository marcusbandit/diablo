import { expect, test } from "bun:test";
import { seenUrl } from "../src/lib/seen";

test("photos and videos get an address of the app's own", async () => {
  for (const type of ["image/png", "image/jpeg", "image/webp", "image/gif", "video/mp4"]) {
    const url = await seenUrl(new Blob(["x"], { type }));
    expect(url).toStartWith("blob:");
    URL.revokeObjectURL(url as string);
  }
});

test("a drawing is written out whole, whatever it says", async () => {
  const drawing = `<svg xmlns="http://www.w3.org/2000/svg"><text>æøå 日本</text>${"<g/>".repeat(20000)}</svg>`;
  for (const type of ["image/svg+xml", "IMAGE/SVG+XML; charset=utf-8"]) {
    const url = (await seenUrl(new Blob([drawing], { type }))) as string;
    expect(url).toStartWith("data:image/svg+xml;base64,");
    expect(new TextDecoder().decode(Uint8Array.from(atob(url.split(",")[1]), (c) => c.charCodeAt(0)))).toBe(drawing);
  }
});

test("a file that is no picture or video has nothing to show", async () => {
  for (const type of ["text/html", "application/xhtml+xml", "text/xml", "image/x+xml", "application/pdf", "application/octet-stream", ""]) expect(await seenUrl(new Blob(["x"], { type }))).toBeNull();
});
