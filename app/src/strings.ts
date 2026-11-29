import type { State } from "./tokens";

/**
 * Every line the den, Talk, Needs you and One ask show, in one place so the wording can be read
 * and changed together. Plain words, sentence case, no dashes.
 */
export const S = {
  state: { resting: "Resting", listening: "Listening", thinking: "Thinking", speaking: "Speaking", trouble: "Trouble" } as Record<State, string>,

  /** The live line: what he is doing right now, and for how long. */
  live: {
    thinking: "thinking",
    seconds: (n: number) => `${n} s`,
    minutes: (n: number) => `${n} min`,
    hours: (n: number) => `${n} h`,
    sep: " · ",
  },
  /** Under a line he sent while a turn was still running. */
  receipt: "Got it, after this step.",

  talk: "Talk to Diablo",
  talkAbout: (room: string) => `Talk about ${room}`,
  den: "Den",
  backToDen: "Back to the den",
  back: "Back",
  older: "Earlier",
  retry: "Not sent. Tap to send again.",

  needs: {
    title: "Needs you",
    label: "Waiting on you",
    open: (n: number) => `Open ${n}`,
    done: "Done",
    nothing: "Nothing needs you, sir.",
    nothingDone: "Nothing answered yet.",
    more: (n: number) => (n === 1 ? "One more" : `${n} more`),
  },

  /** The small line above an ask that says what kind of ask it is. */
  kind: {
    question: "Question",
    mail: "Mail",
    approval: "Approval",
    task: (title: string) => title,
  },

  ask: {
    pick: "I'd pick this",
    own: "Or say it in your own words",
    send: "Send",
    picked: (labels: string) => `You said ${labels}`,
    answered: "Answered",
    expired: "Expired",
    cancelled: "Withdrawn",
    superseded: "Replaced by a newer question",
    gone: "That one is answered already.",
    failed: "The hub did not take the answer.",
    /** The answer on an approval that also keeps a standing yes. */
    always: "Always",
    /** How a settled approval reads when he said Always with it. */
    withAlways: (labels: string) => (labels ? `${labels}, always` : "Always"),
    /** The line a task's answer goes to Diablo as, so he can carry it to the thread that asked. */
    forTask: (title: string, answer: string) => `About "${title}": ${answer}`,
  },

  tasks: {
    working: (n: number) => `${n} working`,
    needs: (n: number) => `${n} needs you`,
    done: (n: number) => `${n} done`,
    failed: (n: number) => `${n} failed`,
    state: { queued: "Queued", working: "Working", waiting: "Needs you", done: "Done", failed: "Failed" } as Record<string, string>,
    on: (machine: string) => `on ${machine}`,
    pr: (n: number | null) => (n ? `Pull request #${n}` : "Pull request"),
    thread: "Open the thread",
    putAway: "Put away",
  },

  /** The standing approvals: what he said Always to, each with Revoke. */
  rules: {
    title: "Said always",
    label: "Standing approvals",
    open: "Standing approvals",
    since: (day: string) => `Since ${day}`,
    used: (n: number) => (n === 1 ? "Used once" : `Used ${n} times`),
    revoke: "Revoke",
    none: "Nothing stands, sir. I ask every time.",
    offline: "Can't reach the hub to show these.",
  },

  rooms: { workout: "Workout", groceries: "Groceries" },
  assist: "Hold power for Diablo",

  pairing: {
    ask: (host: string) => `Pair with ${host}?`,
    yes: "Pair",
    no: "Not now",
    working: "Pairing",
  },
} as const;
