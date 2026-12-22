import { describe, expect, test } from "bun:test";
import { FILE_BYTES, fitting, pasted, pictures, sizeWords } from "../src/views/attach/files";

const file = (name: string, size = 10, type = "") => ({ name, size, type });

describe("attachments", () => {
  test("empty and oversized files stay out, and each is named", () => {
    const { files, problems } = fitting([file("a.txt"), file("b.txt", 0), file("c.mp4", FILE_BYTES + 1), file("d.bin", FILE_BYTES)], 0);
    expect(files.map((f) => f.name)).toEqual(["a.txt", "d.bin"]);
    expect(problems).toHaveLength(2);
    expect(problems[0]).toContain("b.txt");
    expect(problems[1]).toContain("c.mp4");
  });
  test("a message holds eight, and one line says so", () => {
    const { files, problems } = fitting(Array.from({ length: 5 }, (_, i) => file(`${i}.png`)), 6);
    expect(files.map((f) => f.name)).toEqual(["0.png", "1.png"]);
    expect(problems).toHaveLength(1);
  });
  test("a picture he cannot look at stays out, and is named", () => {
    const { files, problems } = fitting([file("a.tiff", 10, "image/tiff"), file("b.png", 10, "image/png"), file("c.svg", 10, "image/svg+xml")], 0);
    expect(files.map((f) => f.name)).toEqual(["b.png", "c.svg"]);
    expect(problems).toHaveLength(1);
    expect(problems[0]).toContain("a.tiff");
  });
  test("a paste with words in it is text, a paste of a picture is a file", () => {
    const picture = new File(["x"], "image.png", { type: "image/png" });
    const paste = (text: string, files: File[]) => pasted({ files: files as unknown as FileList, getData: () => text });
    expect(paste("", [picture])).toEqual([picture]);
    expect(paste("a cell", [picture])).toEqual([]);
    expect(paste("see https://example.com/a.png", [picture])).toEqual([]);
    for (const place of ["https://example.com/a.png", "file:///tmp/image.png", "/tmp/made up/image.png", "C:\\made up\\image.png", "image.png"])
      expect(paste(place, [picture])).toEqual([picture]);
    expect(paste("", [])).toEqual([]);
  });
  test("only pictures are looked at, and sizes read well", () => {
    expect(pictures([{ media_type: "image/png" }, { media_type: "text/plain" }, {}])).toEqual([{ media_type: "image/png" }]);
    expect([sizeWords(), sizeWords(12), sizeWords(2048), sizeWords(1.5 * 1024 * 1024)]).toEqual(["", "12 bytes", "2 KB", "1.5 MB"]);
  });
});
