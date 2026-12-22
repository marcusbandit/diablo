import { expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { Markdown } from "../src/ui/Markdown";

const drawn = (source: string) => renderToStaticMarkup(createElement(Markdown, { source }));

test("a picture from an address is a link, so nothing is fetched before he taps it", () => {
  const html = drawn("Look: ![the lamp](https://evil.example/p.png?d=secret) and ![](//evil.example/x) and <img src=https://evil.example/y>");
  expect(html).not.toContain("<img");
  expect(html).toContain('<a href="https://evil.example/p.png?d=secret"');
  expect(html).toContain(">the lamp</a>");
});
