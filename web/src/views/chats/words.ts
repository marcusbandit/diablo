/** The words of the Chat apps page. What is said of each app comes with the app from the hub. */
export const WORDS = {
  title: "Chat apps",
  loading: "Loading chat apps",
  states: { off: "", starting: "Connecting", on: "", problem: "Not working" },
  unpaired: "Not paired yet",
  set_up: "Set up",
  go_on: "Finish setup",
  again: "Set up again",
  open: "Open {name}",
  everything: "Send everything here too",
  other: "Use another account",
  remove: "Disconnect",
  keep: "Keep",
  removed: "{name} is disconnected",
  wizard: {
    title: "Diablo in {name}",
    him: "Is the washing machine done?",
    he: "It finished ten minutes ago, sir.",
    start: "Start",
    next: "Next",
    back: "Back",
    check: "Connect",
    checking: "Checking",
    copy: "Copy",
    copied: "Copied",
    later: "Close",
    step: "Step {n} of {all}",
    code: "Send this code to Diablo in {name}",
    waiting: "Waiting for your code",
    fresh: "New code",
    done: "{name} is ready",
    done_as: "Diablo answers {owner} and no one else.",
    finish: "Done",
  },
};

/** The words with what belongs in them. */
export const filled = (words: string, values: Record<string, string | number>): string => words.replace(/\{(\w+)\}/g, (_, key: string) => String(values[key] ?? ""));
