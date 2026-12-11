import type { Cause } from "./engine/hubload";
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

  /** The badge on his line and the sheet behind it: what sent it, and what came with it. */
  origin: {
    expand: "Expand",
    close: "Close",
  },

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

  mail: {
    open: "Open in Gmail",
    unread: "Still unread",
    due: (when: string) => `Due ${when}`,
    pastDue: (when: string) => `Was due ${when}`,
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

  rooms: { workout: "Workout", groceries: "Groceries", reminders: "Reminders", camera: "Camera", taste: "Taste" },

  /** The Taste room: what he and his people like and dislike. */
  taste: {
    count: (n: number) => (n === 1 ? "thing noted" : "things noted"),
    empty: "Nothing noted yet, sir.",
    add: "Add",
    newTitle: "New entry",
    editTitle: "Edit entry",
    item: "Item",
    itemPlaceholder: "Mushrooms",
    person: "Person",
    personPlaceholder: "You",
    category: "Category",
    otherCategoryPlaceholder: "Category name",
    context: "Context",
    contextPlaceholder: "On pizza",
    note: "Note",
    stance: "Stance",
    aspiration: "Goal",
    save: "Save",
    remove: "Remove",
    cancel: "Cancel",
    stances: { love: "Love", like: "Like", neutral: "Neutral", dislike: "Dislike", hate: "Hate", avoid: "Avoid" } as Record<string, string>,
    categories: { food: "Food", clothing: "Clothing", style: "Style", places: "Places", sites: "Sites", music: "Music", other: "Other" } as Record<string, string>,
    aspirations: { "": "None", toward: "Grow to like", away: "Move away" } as Record<string, string>,
    secondHand: "Second hand",
    guessed: "Guessed",
    you: "You",
    offline: "I can't reach the hub, sir.",
  },
  ears: { label: "Listening", on: "On", talking: "On", trouble: "Stopped", off: "Off" },
  room: { thinking: "Thinking", open: "Show answers", close: "Hide answers", here: (name: string) => `${name} on this page` },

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

  /** The room camera, live. */
  camera: {
    title: "Camera",
    open: "Open camera",
    full: "Show full screen",
    close: "Close full screen",
    waking: "Waiting for the camera, sir.",
    away: (host: string) => `${host} isn't answering, so I have no picture.`,
    itsBox: "The camera's computer",
    unplugged: "The camera isn't plugged in, sir.",
    failed: "The camera stopped, so I'm trying again.",
    hub: "I can't reach the hub, sir.",
    off: "Camera off",
    turnedOff: "The camera is off, sir.",
    turnOff: "Turn the camera off",
    turnOn: "Turn the camera on",
    overlayOn: "Show pose overlay",
    overlayOff: "Hide pose overlay",
    gestures: {
      hand_up_left: "Left hand up",
      hand_up_right: "Right hand up",
      both_hands_up: "Both hands up",
      wave_left: "Waving left hand",
      wave_right: "Waving right hand",
    } as Record<string, string>,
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

  /** Health Connect and location: what he can ask once Diablo may read them. */
  health: {
    label: "Health",
    headline: {
      ask: "Let me see how you are, sir.",
      done: "I can see everything now, sir.",
      partial: "I see part of it, sir.",
      denied: "Your phone said no, sir.",
      missing: "I need Health Connect first, sir.",
    },
    gains: [
      { title: "Sleep", question: "How did I sleep last night?" },
      { title: "Heart", question: "What is my resting heart rate?" },
      { title: "Body", question: "How has my weight changed?" },
      { title: "Activity", question: "How many steps did I take today?" },
      { title: "Food", question: "What did I eat today?" },
      { title: "Phone", question: "Where is my phone?" },
    ],
    steps: (n: number) => `${n.toLocaleString("en-US")} steps so far, sir.`,
    hc: {
      title: "Health Connect",
      off: "Not allowed",
      some: (n: number, m: number) => `${n} of ${m} allowed`,
      all: "All allowed",
      allow: "Allow Health Connect",
      rest: "Allow the rest",
      open: "Open Health Connect",
      get: "Get Health Connect",
      manage: "Manage",
    },
    loc: {
      title: "Location",
      off: "Not allowed",
      whileUsing: "While in use",
      always: "All the time",
      allow: "Allow location",
      alwaysButton: "Always allow",
      open: "Open settings",
      manage: "Manage",
    },
    next: "Done",
    later: "Later",
    settings: "Health and location",
    connected: (ago: string | null) => (ago ? `Connected · ${ago} ago` : "Connected"),
    partial: (n: number, m: number) => `${n} of ${m} allowed`,
    off: "Not connected",
    absent: "Health Connect missing",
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

  /** Calls by name: the introduction and its line in Settings. */
  calls: {
    label: "Calls",
    ask: "Say call and a name. I'll ring them, sir.",
    done: "I can place your calls, sir.",
    dialer: "I'll open the dialer. You press call, sir.",
    question: "Call Alex",
    answer: "Calling Alex Example, sir.",
    sample: { name: "Alex Example", kind: "Mobile" },
    allow: "Allow contacts and calls",
    settingsOpen: "Open settings",
    next_: "Done",
    later: "Later",
    then: "then",
    blocked: ["Permissions", "Contacts", "Allow"],
    blockedCalls: ["Permissions", "Phone", "Allow"],
    settings: "Calls by name",
    on: "On",
    dialerOnly: "Dialer only",
    off: "Off",
  },

  /** Bedtime: Milim's nudge when he reads in bed past lights out, its introduction and its line in Settings. */
  bedtime: {
    label: "Bedtime",
    ask: "Let me see your open app so I can send you to sleep.",
    done: "I'll nudge you to sleep when you read too late.",
    sample: { name: "Milim", time: "03:32", line: "Good chapter? Finish this one, then get some sleep." },
    allow: "Allow usage access",
    next_: "Done",
    later: "Later",
    then: "then",
    clicks: ["Diablo next", "Permit usage access"],
    settings: "Bedtime nudge",
    on: "On",
    off: "Off",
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
    hook: {
      tag: "Added",
      add: "Add to Diablo",
      adding: "Adding",
      remove: "Remove",
      removing: "Removing",
      addFailed: "Could not add, try again",
      removeFailed: "Could not remove, try again",
    },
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

  /** Hub status in Settings, and why the hub can't be reached. */
  hubStatus: {
    headline: {
      restarting: "Restarting, sir. Back in a moment.",
      overloaded: "The hub is overloaded. Back soon.",
      busy: "The hub is busy and slow to answer.",
      calm: "I can't reach the hub. It may be down.",
      unknown: "I can't reach the hub, sir.",
    } as Record<Cause, string>,
    line: {
      restarting: (d: string) => `Couldn't reach Diablo for ${d}. He is restarting and should be back in a moment.`,
      overloaded: (d: string) => `Couldn't reach Diablo for ${d}. Last check showed him very busy, so he is likely overloaded and should be back soon.`,
      busy: (d: string) => `Couldn't reach Diablo for ${d}. Last check showed him busy, so he is likely slow to answer.`,
      calm: (d: string) => `Couldn't reach Diablo for ${d}. Last check looked calm, so the hub may be down or restarting, or the network is out.`,
      unknown: (d: string) => `Couldn't reach Diablo for ${d}. No earlier check to go by, so the hub may be down or the network is out.`,
    } as Record<Cause, (duration: string) => string>,
    fine: (level: string) => `Reachable and ${level}.`,
    section: "Hub status",
    status: "Status",
    level: { calm: "Calm", busy: "Busy", overloaded: "Overloaded" } as Record<string, string>,
    lastContact: "Last contact",
    reconnect: "Reconnect",
    never: "Never",
    ago: (d: string) => `${d} ago`,
    turns: "Running turns",
    sessions: "Claude sessions",
    subagents: "Helper agents",
    watched: "Watched threads",
    mcp: "MCP servers",
    started: "Diablo processes",
    startedValue: (count: number, memory: string) => `${count} using ${memory}`,
    processes: "All processes",
    cpu: "CPU",
    cpuValue: (load: string, cores: number) => `Load ${load} on ${cores} cores`,
    memory: "Memory",
    memoryValue: (free: string, total: string) => `${free} free of ${total}`,
    swap: "Swap",
    swapValue: (used: string) => `${used} used`,
    restarts: "Restarts in 24 h",
    failures: "Recent outages",
    failureValue: (d: string) => `Out ${d}`,
    failureOngoing: "Still out",
    noFailures: "None",
  },

  menu: { open: "Open menu", close: "Close menu" },

  picture: { close: "Close picture", untitled: "Open picture" },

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

  /** Replying to one line: the quote above the field and inside the reply, and the long press menu. */
  reply: {
    reply: "Reply",
    copy: "Copy",
    you: "You",
    card: "Card",
    files: (names: string) => `Attached: ${names}`,
    close: "Cancel reply",
    show: "Show original message",
    quoted: "Replying to",
  },

  /** The divider above each day's first line in the conversation. */
  days: {
    today: "Today",
    yesterday: "Yesterday",
    weekday: ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
    month: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    date: (day: number, month: string, year: number | null) => (year == null ? `${day} ${month}` : `${day} ${month} ${year}`),
  },

  /** Voice mode: the four dots, full screen. */
  voice: {
    open: "Start voice",
    dictate: "Dictate",
    dictateStop: "Stop dictating",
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
