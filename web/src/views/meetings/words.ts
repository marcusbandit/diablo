import type { MeetingStep } from "@diablo/hub";

/** The words of the Meetings page. */
export const WORDS = {
  title: "Meetings",
  loading: "Loading",
  gets: "Diablo joins online meetings for you",
  ask: "Take notes in the weekly planning meeting at 14:00",
  card: {
    title: "Weekly planning",
    parts: [
      ["Decisions", ["The budget is 40,000 kr."]],
      ["Who does what", ["Bo sends the numbers on Friday", "Karen books the room"]],
    ] as [string, string[]][],
  },
  answer: "They need you to approve the budget by Friday.",
  facts: ["Joins Google Meet, Zoom and Teams as a guest", "Everyone can see it is an AI assistant taking notes", "Speaks only when somebody says its name", "No audio is saved, only the transcript and notes"],
  browser_first: "Set up the browser first",
  set_up: "Set up on {box}",
  again: "Set up again",
  steps: { install: "Installing on {box}", try: "Testing setup" } satisfies Record<MeetingStep, string>,
  ready: "Meetings are ready",
  lacks: "Missing: {what}",
  switch: "Join meetings",
  shown: "Shown as {name}",
  off: "Off",
  longest: "Longest meeting",
  hours: "{n} h",
  coming: "Upcoming",
  call_off: "Cancel",
  called_off: "Cancelled",
  joining: "Joining",
  recent: "Recent",
  none: "No meetings yet",
  failed: "Failed",
  notes: "Open notes",
};
