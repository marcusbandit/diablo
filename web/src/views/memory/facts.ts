import type { MemoryFact, MemoryPage } from "@diablo/hub";

export type Tab = "all" | MemoryFact["stage"];

/** The facts of a tab, newest first. All leaves out the forgotten ones, which have a tab of their own. */
export function factsOf(page: MemoryPage, tab: Tab, tag = ""): MemoryFact[] {
  const groups = page.groups.filter((g) => (tab === "all" ? g.stage !== "let_go" : g.stage === tab));
  const facts = groups.flatMap((g) => g.facts).filter((f) => !tag || f.tags.includes(tag));
  return tab === "all" ? facts.sort((a, b) => b.ts - a.ts) : facts;
}

export function countOf(page: MemoryPage, tab: Tab): number {
  return page.groups.reduce((n, g) => n + ((tab === "all" ? g.stage !== "let_go" : g.stage === tab) ? g.count : 0), 0);
}

/** Every tag of the page, the most used first. */
export function tagsOf(page: MemoryPage): string[] {
  const seen = new Map<string, number>();
  for (const g of page.groups) for (const f of g.facts) for (const t of f.tags) seen.set(t, (seen.get(t) ?? 0) + 1);
  return [...seen].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([t]) => t);
}

export function tagsIn(line: string): string[] {
  return [...new Set(line.split(",").map((t) => t.trim()).filter(Boolean))];
}
