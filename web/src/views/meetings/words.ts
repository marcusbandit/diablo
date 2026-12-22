import type { MeetingStep } from "@diablo/hub";

/** The words of the Meetings page. */
export const WORDS = {
  title: "Meetings",
  loading: "Loading",
  gets: "Diablo sits in online meetings for you",
  ask: "Take notes in the weekly plan at 14",
  card: {
    title: "Weekly plan",
    parts: [
      ["Decisions", ["The budget is 40,000 kr."]],
      ["Who does what", ["Bo sends the numbers on Friday", "Karen books the room"]],
    ] as [string, string[]][],
  },
  answer: "They need your yes to the budget by Friday.",
  facts: ["Joins Google Meet, Zoom and Teams as a guest", "Everybody sees it is an AI assistant that takes notes", "Speaks only when somebody says its name", "No sound is kept, only the words and the notes"],
  browser_first: "Set up the browser first",
  set_up: "Set up on {box}",
  again: "Set up again",
  steps: { install: "Installing on {box}", try: "Trying it out" } satisfies Record<MeetingStep, string>,
  ready: "Meetings are ready",
  lacks: "Missing: {what}",
  switch: "Sit in meetings",
  shown: "Shown as {name}",
  off: "Off",
  longest: "Longest meeting",
  hours: "{n} h",
  coming: "Coming",
  call_off: "Call off",
  called_off: "Called off",
  joining: "Joining",
  recent: "Recent",
  none: "No meetings yet",
  failed: "Not joined",
  notes: "Open the notes",
};
