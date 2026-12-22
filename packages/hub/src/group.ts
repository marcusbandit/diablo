/** The group room: docs/group.md. */
import type { Block } from "./types";

/** `own` is one of the hub's own two. One he added has a `brief` instead, and neither tools nor a memory. */
export type GroupMember = { id: string; name: string; brief: string; own: boolean };

/** `who` is "him" or a member's id, also of one who left since. */
export type GroupLine = { id: number; at: number; who: string; name: string; text: string; objects: Block[]; problem: string };

/** `away` are the hub's own he took out, and `writing` who answers now, with what the work is called. */
export type GroupRoom = {
  members: GroupMember[];
  away: GroupMember[];
  most: number;
  least: number;
  lines: GroupLine[];
  writing: { id: string; name: string; words: string } | null;
};
