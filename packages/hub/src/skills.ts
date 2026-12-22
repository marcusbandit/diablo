/** What Diablo knows how to do: docs/api.md, "Skills". */

export type Skill = { name: string; description: string; learned: boolean; on: boolean; from?: string };

/** `stamp` names this state of it, and is empty when the text was scrubbed for a stream. */
export type WholeSkill = Skill & { steps: string; stamp: string; files: string[] };

export type ForgottenSkill = { name: string; description: string; at: number };

export type SkillList = { skills: Skill[]; forgotten: ForgottenSkill[] };

export type SkillText = { description: string; steps: string };

/** A file he picked, its data in base64, or null for one too large to send. */
export type PickedFile = { path: string; data: string | null };

/** A skill from elsewhere as he sees it before his yes. `there` is "update" when it takes the place of an older one of the
 * same source, and "edited" when he changed that one. `line` is where the problem stands. */
export type FoundSkill = {
  name: string;
  description: string;
  steps: string;
  there: "" | "update" | "edited";
  problem: string;
  line: { file: string; number: number; text: string } | null;
  files: { path: string; text: string; runs: boolean }[];
  left_out: string[];
  left_more: number;
  touches: { programs: string[]; sites: string[]; files: string[]; tools: string[]; more: { programs?: number; sites?: number; files?: number; tools?: number } };
};

export type SkillLook = { id: string; from: string; skills: FoundSkill[] };
