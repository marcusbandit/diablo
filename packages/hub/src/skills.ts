/** What Diablo knows how to do: docs/api.md, "Skills". */

export type Skill = { name: string; description: string; learned: boolean; on: boolean };

/** `stamp` names this state of it, and is empty when the text was scrubbed for a stream. */
export type WholeSkill = Skill & { steps: string; stamp: string };

export type ForgottenSkill = { name: string; description: string; at: number };

export type SkillList = { skills: Skill[]; forgotten: ForgottenSkill[] };

export type SkillText = { description: string; steps: string };
