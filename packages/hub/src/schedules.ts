/** Scheduled work: docs/api.md, "Scheduled work". */

export type ScheduleKind = "task" | "message" | "remind" | "order";
export type RunState = "running" | "waiting" | "retry" | "needs_input" | "done" | "failed" | "did_not_run";

export type ScheduleRun = {
  id: string;
  schedule: number;
  kind: ScheduleKind;
  title: string;
  state: RunState;
  error: string;
  due: number;
  started: number | null;
  finished: number | null;
  attempt: number;
  next_try: number | null;
  late: boolean;
  manual: boolean;
  missed: number;
  lands: "room" | "history";
  /** The id of the answer in his room. */
  message: number | null;
  /** What happened that started it, for a standing order; "" for the rest. */
  because: string;
  /** One line of the answer; the whole of it on a WholeRun. */
  reply: string;
};

export type WholeRun = ScheduleRun & { text: string; steps: { step: string; tool: string }[]; model: string };

export type ScheduleOptions = { name: string; model: string; effort: string; lands: "room" | "history"; notify: boolean };

export type Schedule = ScheduleOptions & {
  id: number;
  kind: ScheduleKind;
  title: string;
  text: string;
  status: "active" | "paused" | "broken";
  recurrence: string;
  /** The recurrence in words. */
  repeats: string;
  /** ISO 8601 in UTC. */
  next: string | null;
  /** The first time, "YYYY-MM-DDTHH:MM" in the zone of the list. */
  time: string;
  home_only: boolean;
  source: string;
  last: ScheduleRun | null;
};

export type ScheduleIdea = { id: string; kind: "task" | "message"; title: string; text: string; due: string; repeat: string };

export type ScheduleList = {
  schedules: Schedule[];
  runs: ScheduleRun[];
  ideas: ScheduleIdea[];
  timezone: string;
  writable: boolean;
  error: string;
  now: number;
};

export type NewSchedule = { kind: "task" | "message"; text: string; due?: string; repeat?: string } & Partial<ScheduleOptions>;
export type ScheduleChange = { text?: string; due?: string; repeat?: string } & Partial<ScheduleOptions>;
export type ComingTimes = { recurrence: string; repeats: string; timezone: string; next: string[]; words: string };
