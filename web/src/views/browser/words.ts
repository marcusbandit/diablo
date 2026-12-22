import type { BrowserStep } from "@diablo/hub";

/** The words of the Browser page. */
export const WORDS = {
  title: "Browser",
  loading: "Loading the browser",
  gets: "He opens web pages and reads them for you",
  ask: "Is the swimming hall open on New Year's Day?",
  address: "swim.example.com/opening-hours",
  page: "Opening hours",
  rows: [
    ["New Year's Eve", "Closed"],
    ["New Year's Day", "10 to 15"],
    ["2 January", "6 to 21"],
  ],
  row: 1,
  answer: "Yes, from 10 to 15.",
  facts: ["Its own logins, never yours", "Public pages only, nothing on your network", "Runs only while he uses it"],
  box: "Computer",
  set_up: "Set up",
  again: "Set up again",
  cancel: "Cancel",
  steps: { install: "Installing on {box}", try: "Trying it out" } satisfies Record<BrowserStep, string>,
  ready: "The browser is ready",
  runs_on: "On {box}",
  off: "Off",
  switch: "Use the browser",
  stop: "Close it now",
  stopped: "The browser is closed",
  recent: "Recent pages",
  none: "No pages yet",
  did: "Done with your approval",
};
