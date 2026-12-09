import type { Persona } from "./persona";
import type { State } from "./tokens";

/**
 * Every line the den, Talk, Needs you, One ask and Memory show, in one place so the wording can be read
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

  /** Attaching photos and files to a message. */
  attach: {
    attach: "Attach",
    photos: "Photos",
    files: "Files",
    remove: (name: string) => `Remove ${name}`,
    again: "Upload failed. Tap to try again.",
    tooBig: "Over 20 MB",
    empty: "Empty file",
    tooMany: "Up to 8 per message",
  },

  flight: {
    status: {
      on_time: "On time",
      changed: "Changed",
      delayed: "Delayed",
      cancelled: "Cancelled",
    },
    booking: "Booking",
    terminal: "Terminal",
    gate: "Gate",
    seat: "Seat",
    was: (time: string) => `was ${time}`,
    by: (date: string) => `By ${date}`,
    nextDay: "+1",
    route: (from: string, to: string) => `${from} to ${to}`,
    days: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
    months: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  },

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

  rooms: { workout: "Workout", groceries: "Groceries", reminders: "Reminders" },

  /** The den's panels, each a glance at a room that opens it. */
  glance: {
    reminders: "Reminders",
    groceries: "Groceries",
    work: "Work",
    trip: "Next trip",
    noReminders: "Nothing set",
    nothingToBuy: "Nothing to buy",
    toBuy: "to buy",
    done: (n: number) => (n === 1 ? "One finished" : `${n} finished`),
    in: (time: string) => `in ${time}`,
    departed: "Departed",
    unit: {
      d: (n: number) => `${n} d`,
      h: (n: number) => `${n} h`,
      min: (n: number) => `${n} min`,
      sec: (n: number) => `${n} s`,
    },
  },

  /** Every task card, opened from the den's Work panel. */
  work: {
    title: "Work",
    label: "Running and finished",
    empty: "Nothing running, sir.",
  },

  /** The reminders room. */
  reminders: {
    title: "Reminders",
    count: (n: number) => (n === 1 ? "reminder set" : "reminders set"),
    cancel: "Cancel",
    empty: "Nothing set, sir.",
    offline: "I can't reach the hub, sir.",
  },

  /** His memory. How sure he is of each fact, and why one was let go, come from the hub in its own words. */
  memory: {
    open: "What I know",
    title: "What I know",
    search: (n: number) => `Search ${n} memories`,
    share: "Share",
    empty: "I don't know anything yet, sir.",
    noMatch: "Nothing like that, sir.",
    offline: "I can't reach the hub, sir.",
    gone: "That one is gone, sir.",
    came: "Where it came from",
    change: "Change",
    forget: "Forget",
    why: "Why let it go, sir?",
    keep: "Keep it",
    save: "Save",
    cancel: "Cancel",
    right: "That's right",
    restore: "Bring it back",
    replacedBy: "Replaced by",
    replaces: "Replaced",
    showInTalk: "Show in Talk",
    backToMemory: "Back to what I know",
  },

  /** How long ago, in the fewest letters: beside a memory in the list. */
  ago: {
    today: "today",
    days: (n: number) => `${n} d`,
    weeks: (n: number) => `${n} w`,
    months: (n: number) => `${n} mo`,
    years: (n: number) => `${n} y`,
  },
  months: ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
  assist: "Hold power for Diablo",

  /** Health Connect: what he burned today, beside what he ate. */
  health: {
    label: "Health",
    ask: "Let me see what you burn, sir.",
    done: "I can see what you burn, sir.",
    denied: "Health Connect said no, sir.",
    missing: "I need Health Connect first, sir.",
    question: "How much have I burned today?",
    eaten: "Eaten",
    burned: "Burned",
    net: "Net",
    steps: "Steps",
    unknown: "?",
    kcal: (n: number) => `${n.toLocaleString("en-US")} kcal`,
    count: (n: number) => n.toLocaleString("en-US"),
    answer: (burned: number, eaten: number) =>
      eaten > burned
        ? `${burned.toLocaleString("en-US")} kcal burned, sir. You ate ${(eaten - burned).toLocaleString("en-US")} more.`
        : `${burned.toLocaleString("en-US")} kcal burned, sir. ${(burned - eaten).toLocaleString("en-US")} more than you ate.`,
    allow: "Allow Health Connect",
    open: "Open Health Connect",
    get: "Get Health Connect",
    next: "Done",
    later: "Later",
    then: "then",
    clicks: ["Allow all", "Allow"],
    clicksBackground: ["Allow all", "Allow", "Allow"],
    settings: "Health data",
    connected: (ago: string | null) => (ago ? `Connected · ${ago} ago` : "Connected"),
    off: "Not connected",
    absent: "Health Connect missing",
    connect: "Connect",
    manage: "Manage",
  },

  /** Google Maps trips, read from its navigation notification. */
  trip: {
    label: "Trips",
    ask: "Let me follow your trips, sir.",
    done: "I can follow your trips, sir.",
    question: "When do I arrive?",
    answer: (eta: string, left: string) => `At ${eta}, sir. ${left} to go.`,
    arrive: "Arrival",
    left: "Time left",
    distance: "Distance",
    next: "Next turn",
    sample: { eta: "14:32", left: "14 min", distance: "5.3 km", next: "Turn right onto River Road", nextDistance: "200 m" },
    allow: "Allow notification access",
    next_: "Done",
    later: "Later",
    then: "then",
    clicks: ["Allow notification access", "Allow"],
    settings: "Google Maps trips",
    on: "On",
    off: "Off",
    driving: (eta: string) => `Arriving ${eta}`,
  },

  /** The hook audit in Settings, Debug. */
  hooks: {
    label: "Debug",
    title: "App hooks",
    run: "Audit hooks for all installed apps",
    again: "Audit again",
    reading: (done: number, total: number) => (total ? `Reading apps · ${done} of ${total}` : "Reading apps"),
    failed: "The audit did not finish",
    search: "Search apps, actions, links",
    export: "Share",
    save: "Save",
    apps: (n: number) => (n === 1 ? "1 app" : `${n.toLocaleString("en-US")} apps`),
    sending: "Sending to Diablo",
    sent: "Sent to Diablo",
    notSent: "Not sent to Diablo",
    send: "Send again",
    none: "No hooks match",
    hooks: (n: number) => (n === 1 ? "1 hook" : `${n.toLocaleString("en-US")} hooks`),
    system: "System app",
    kind: { activity: "Activity", service: "Service", receiver: "Receiver", provider: "Provider", shortcut: "Shortcut", action: "App action" } as Record<string, string>,
    kinds: { activity: "Activities", service: "Services", receiver: "Receivers", provider: "Providers", shortcut: "Shortcuts", action: "App actions" } as Record<string, string>,
    needs: (permission: string) => `Needs ${permission}`,
    add: "Add to Diablo",
    adding: "Sending",
    added: "Sent to Diablo",
    addFailed: "Not sent, try again",
    version: (v: string) => `Version ${v}`,
  },

  /** A newer build of the app, offered on the den and in Settings. */
  update: {
    available: (v: string) => `Version ${v} is ready, sir`,
    update: "Update",
    later: "Later",
    downloading: (v: string, percent: number | null) => (percent == null ? `Downloading ${v}` : `Downloading ${v} · ${percent}%`),
    ready: (v: string) => `Downloaded ${v}, ready to install`,
    install: "Install",
    allow: "Allow installs once. After this, updates install from inside the app.",
    openSettings: "Open settings",
    again: "Try again",
    failed: {
      download: "The download did not finish",
      install: "Android's installer did not open",
      older: "That build is not newer than this one",
      signer: "That build is signed with a different key, so Android will refuse it",
      package: "That file is a different app",
    },
  },

  /** Claude's sign-in on the hub: the den's notice while it ran out, and the sign-in page. */
  claude: {
    notice: "Claude is signed out, sir. Gemini is answering for now.",
    signIn: "Sign in",
    title: "Claude",
    label: "Hub sign-in",
    needed: "Claude is signed out. Gemini is answering for now.",
    fine: "Claude is signed in.",
    unknown: "Can't reach the hub to check.",
    open: "Open sign-in page",
    opening: "Opening sign-in page",
    openAgain: "Open page again",
    code: "Paste the code",
    confirm: "Confirm",
    checking: "Checking the code",
    done: "Claude is signed in, sir.",
    close: "Done",
    again: "Try again",
    startOver: "Start over",
    expired: "Sign-in timed out. Start over.",
    offline: "Can't reach the hub.",
    failed: (detail: string) => `Sign-in failed: ${detail}`,
  },

  settings: {
    title: "Settings",
    app: "App",
    voice: "Voice",
    hub: "Hub",
    phone: "Phone",
    debug: "Debug",
    intro: "Show introduction",
    label: "App and version",
    version: "Version",
    build: (name: string, code: number) => `${name} (${code})`,
    web: "Web",
    check: "Check for updates",
    checking: "Checking",
    current: "Up to date, sir",
    offline: "Can't reach the hub to check",
    claude: "Claude",
    claudeFine: "Signed in",
    claudeNeeded: "Signed out",
    claudeOpen: "Sign in again",
    wake: "Wake by name",
    wakeOn: "Turn on",
    wakeStop: "Turn off",
    hearing: {
      listening: "Listening",
      paused: "Talking",
      starting: "Starting",
      no_models: "Waiting for the hub",
      no_mic: "Mic in use",
      trouble: "Stopped",
      blocked: "Open the app to start",
      off: "Off",
    } as Record<string, string>,
  },

  menu: { open: "Open menu", close: "Close menu" },

  persona: {
    everyone: "Everyone",
    name: { diablo: "Diablo", milim: "Milim" } as Record<Persona, string>,
    filter: "Show the conversation with",
  },

  chat: {
    greeting: "How may I help, sir?",
    latest: "Scroll to latest",
    needs: (n: number) => (n === 1 ? `${n} needs you` : `${n} need you`),
  },

  /** Voice mode: the four dots, full screen. */
  voice: {
    open: "Start voice",
    listen: "Start listening",
    send: "Send now",
    end: "End voice",
    mic: "Please allow the microphone, sir.",
  },

  drawer: {
    today: "Today",
    sets: (n: number) => (n === 1 ? `${n} set` : `${n} sets`),
  },

  /** The first launch: one idea a page, then pairing. */
  welcome: {
    chat: "Ask anything, hand off tasks",
    voice: "Talk out loud anytime",
    today: "Your day in one place",
    pair: "Pair with your hub",
    code: "ABCD-EFGH",
    pairButton: "Pair",
    paired: "Paired and ready, sir",
    next: "Next",
    start: "Get started",
    later: "Not now",
    close: "Close introduction",
  },

  pairing: {
    ask: (host: string) => `Pair with ${host}?`,
    yes: "Pair",
    no: "Not now",
    working: "Pairing",
  },
} as const;
