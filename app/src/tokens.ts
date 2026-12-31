/**
 * The one source for how Diablo's app looks: colours, type, spacing, corners and motion.
 * Calm and chat first: a near black canvas, his words without a bubble, yours in a soft grey
 * one, and colour only where it means something. Pictures: docs/app/design/. Screens: docs/app-map.md.
 */

/** Dark only until someone besides Marcus uses the app. */
export const color = {
  bg: "#131416",
  /** The drawer, sheets and the left half when split. */
  surface: "#191a1d",
  /** Cards, the composer and grouped rows. */
  raised: "#222327",
  /** A pressed or selected row on a raised surface. */
  press: "#2c2e33",
  line: "#2a2c30",
  text: "#ececee",
  sub: "#b4b8be",
  dim: "#868b92",

  /** His words sit on the canvas; a block he draws sits on this. */
  his: "#222327",
  hisLine: "#3a3d42",
  /** Your bubble: soft grey with light ink. */
  mine: "#2c2e33",
  mineInk: "#ececee",

  /** Voice mode's canvas. */
  voice: "#0c0d0f",
  scrim: "rgba(0,0,0,0.55)",

  calm: "#191a1d",
  calmInk: "#ececee",
  /** Something needs you. The only loud colour in the app. */
  attention: "#e8975f",
  attentionInk: "#22140a",
} as const;

/** What he is doing, in the orb's colours (presence/Style.qml): the voice dots and the working line. */
export const state = {
  resting: "#545d67",
  listening: "#7fb3d4",
  thinking: "#e0915a",
  speaking: "#6fc49a",
  trouble: "#f29ba8",
} as const;

export type State = keyof typeof state;

/** How well he has a Japanese word, as he names it. */
export const learned = {
  green: state.speaking,
  yellow: "#e6c55c",
  red: state.trouble,
} as const;

/** The same in text, with the ink of a word he was never asked. */
export const learnedInk = { ...learned, new: color.sub } as const;

/**
 * Training groups in the workout charts, in this fixed order: the dataviz reference palette's
 * dark steps (blue, aqua, yellow, violet), checked against bg with its validator. Orange stays
 * out: it is attention's colour here.
 */
export const group = {
  push: "#338ced",
  pull: "#00a888",
  legs: "#d28e05",
  core: "#9887ef",
} as const;

/** The three macros in the Meals room's day bar, from the same checked steps as the training groups. */
export const macro = {
  protein_g: group.push,
  carbs_g: group.legs,
  fat_g: group.core,
} as const;

/**
 * Each paid service in the usage chart, its colour wherever it shows. The same checked steps as the
 * training groups with the palette's orange and magenta, in the order its validator passed them;
 * the desktop launcher uses the same hues. Only dots and lines wear them.
 */
export const service: Record<string, string> = {
  openrouter: group.push,
  claude: "#e76624",
  fish: group.pull,
  groq: group.legs,
  cartesia: "#e24d8b",
  fireworks: group.core,
};

/** A day's share of a limit that is overrun, a step darker for each whole day over: banditshell's tones. */
export const overuse = ["#ef4444", "#c42828", "#961818", "#6e0f0f", "#4d0909", "#330505"] as const;

/**
 * Eaten minus burned, on either side of zero: a cool and a warm step checked against raised with the
 * dataviz validator, neither of them a macro's colour. Charts also say it with an arrow and a word.
 */
export const energy = {
  deficit: "#2fa7b5",
  surplus: "#e0708c",
} as const;

/** Who is speaking: each assistant's stripe and name colour in the conversation. The desktop cards
 * (presence/Style.qml) and the watch (Theme.kt) hold the same values; tests/presence/speakers.test.mjs
 * checks them. */
export const speaker = {
  diablo: "#a58bf5",
  milim: "#f07fae",
} as const;

/** Status chips, filled, with dark ink. */
export const tone = {
  fail: "#ec6a6a",
  warn: color.attention,
  ok: state.speaking,
  info: color.press,
  ink: "#1b1f23",
} as const;

/** A browser has a document; the phone does not. Android names its Roboto weights as families. */
const WEB = typeof document !== "undefined";
const SANS = WEB ? "system-ui, -apple-system, Roboto, sans-serif" : "sans-serif";
const SANS_MEDIUM = WEB ? SANS : "sans-serif-medium";

/** The system sans for reading and controls, Bricolage only for display: titles and big numbers. */
export const font = {
  regular: SANS,
  body: SANS,
  medium: SANS_MEDIUM,
  heavy: SANS_MEDIUM,
  display: "BricolageGrotesque-Medium",
  displayHeavy: "BricolageGrotesque-ExtraBold",
} as const;

/** Sizes in dp with line heights that read in long runs. */
export const type = {
  small: { fontSize: 12, lineHeight: 16 },
  sub: { fontSize: 13.5, lineHeight: 19 },
  body: { fontSize: 15, lineHeight: 21 },
  chat: { fontSize: 16, lineHeight: 25 },
  row: { fontSize: 16, lineHeight: 22 },
  voice: { fontSize: 21, lineHeight: 30 },
  title: { fontSize: 20, lineHeight: 26 },
  head: { fontSize: 28, lineHeight: 34 },
  big: { fontSize: 52, lineHeight: 58 },
} as const;

/** Spacing steps of 4 dp: space(3) is 12. */
export const space = (n: number) => n * 4;

export const radius = {
  control: 18,
  field: 14,
  card: 20,
  bubble: 22,
  composer: 26,
  tail: 22,
} as const;

/** Durations in ms. Every animation also honours the system's reduce-motion setting. */
export const motion = {
  ink: 1100,
  fade: 260,
  sweep: 1400,
  dot: 420,
  glide: 240,
  drawer: 280,
} as const;

/** The faces he has, by state; each is a folder under assets/faces. */
export const faceFor: Record<State, string> = {
  resting: "asleep",
  listening: "listening",
  thinking: "thinking",
  speaking: "talking",
  trouble: "sorry",
};
