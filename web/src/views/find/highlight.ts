import { wordsOf } from "../../lib/find";

const ALL = "find";
const NOW = "find-now";

/**
 * Marks the words in the rows of the conversation, stronger in the message he is at. It draws over
 * the text with the browser's own highlights, so nothing React made changes.
 */
export function highlight(root: HTMLElement | null, query: string, at: number | null): void {
  if (typeof CSS === "undefined" || !("highlights" in CSS)) return;
  CSS.highlights.delete(ALL);
  CSS.highlights.delete(NOW);
  const words = wordsOf(query);
  if (!root || !words.length) return;
  const all: Range[] = [];
  const now: Range[] = [];
  for (const row of root.querySelectorAll<HTMLElement>("[data-id]")) {
    const text = row.textContent?.toLowerCase() ?? "";
    if (!words.every((w) => text.includes(w))) continue;
    const mine = Number(row.dataset.id) === at ? now : all;
    const walk = document.createTreeWalker(row.querySelector(".msgbody") ?? row, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) {
      const node = walk.currentNode as Text;
      const line = node.data.toLowerCase();
      if (line.length !== node.data.length) continue;
      for (const w of words) {
        for (let i = line.indexOf(w); i >= 0; i = line.indexOf(w, i + w.length)) {
          const range = document.createRange();
          range.setStart(node, i);
          range.setEnd(node, i + w.length);
          mine.push(range);
        }
      }
    }
  }
  if (all.length) CSS.highlights.set(ALL, new Highlight(...all));
  if (now.length) CSS.highlights.set(NOW, new Highlight(...now));
}
