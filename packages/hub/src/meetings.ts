/** Online meetings he sits in for the owner: docs/api.md, "Meetings". What is said in one is a Talk (calls.ts). */

export type OnlineMeeting = {
  id: string;
  state: "coming" | "joining" | "there" | "done" | "failed" | "called off";
  title: string;
  /** Google Meet, Zoom or Teams. */
  service: string;
  at: number;
  /** The id of its Talk, empty before there is one. */
  dialogue: string;
  /** The artifact with the notes, empty without one. */
  artifact: string;
  people: string[];
  problem: string;
  result: string;
  joined: number | null;
  ended: number | null;
};

export type MeetingStep = "install" | "try";

export type Meetings = {
  on: boolean;
  ready: boolean;
  /** Whether the seat was put on a computer. */
  set_up: boolean;
  /** Whether his browser is, which has to come first. */
  browser: boolean;
  box: string;
  /** What setting it up does now, empty when nothing is under way. */
  step: MeetingStep | "";
  steps: MeetingStep[];
  problem: string;
  /** The name everybody in a meeting sees. */
  name: string;
  most_hours: number;
  lacks: { id: string; label: string }[];
  /** The one he sits in is among them. */
  coming: OnlineMeeting[];
  recent: OnlineMeeting[];
};

export type MeetingsChange = { on?: boolean; most_hours?: number };
