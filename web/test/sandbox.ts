/** Prints the frame of an artifact page for web/test/sandbox.py: stdin is {agent, pages: {name: html}}. `still` holds the same pages the way they are only looked at. */
import { keepFocus, PAGE_SANDBOX, pageDoc, readsAhead, STILL_SANDBOX, stillDoc } from "../src/lib/sandbox";

const { agent, pages }: { agent: string; pages: Record<string, string> } = JSON.parse(await Bun.stdin.text());
const style = { getPropertyValue: () => "#123456" };
const index = await Bun.file(new URL("../index.html", import.meta.url)).text();
const policy = /<meta http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(index)?.[1] ?? "";
const written = readsAhead(agent);
const made = (doc: typeof pageDoc) => Object.fromEntries(Object.entries(pages).map(([name, html]) => [name, doc(html, style, written)]));
console.log(JSON.stringify({ written, sandbox: PAGE_SANDBOX, stillSandbox: STILL_SANDBOX, policy, keepFocus: keepFocus.toString(), docs: made(pageDoc), still: made(stillDoc) }));
