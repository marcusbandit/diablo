import type { SkillList } from "@diablo/hub";

export type Tab = "learned" | "shipped" | "forgotten";

/** "make-tea" as he reads it. */
export function titled(name: string): string {
  const words = name.replace(/-/g, " ").replace(/\b(\d)d\b/g, "$1D").replace(/\bt3\b/g, "T3");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function filled(words: string, name: string): string {
  return words.replace("{name}", () => titled(name));
}

export const learnedOf = (list: SkillList) => list.skills.filter((s) => s.learned);
export const shippedOf = (list: SkillList) => list.skills.filter((s) => !s.learned);
