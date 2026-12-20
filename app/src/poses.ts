/**
 * The little figures on the workout picker's tiles: one pose per kind of move, drawn as strokes in
 * a 24 by 24 box, facing left. Props (a bar, a box, the floor) are drawn faint behind the figure.
 */

export type Pose =
  | "pushup"
  | "lean"
  | "handstand"
  | "dip"
  | "pullup"
  | "row"
  | "squat"
  | "lunge"
  | "split"
  | "stepUp"
  | "bridge"
  | "legRaise"
  | "hollow"
  | "plank"
  | "situp"
  | "run"
  | "stand"
  | "weights";

export type Glyph = {
  /** The figure's strokes, as SVG path data. */
  body: string[];
  /** The head's centre; every head has the same size. */
  head?: [number, number];
  /** Props, drawn faint. */
  props?: string[];
  /** Strokes drawn heavier than the rest, for plates and weights. */
  heavy?: string[];
};

export const HEAD = 2;
export const STROKE = 1.9;

const FLOOR = "M2.5 20.8 H21.5";

export const GLYPHS: Record<Pose, Glyph> = {
  pushup: { head: [4.3, 9.4], body: ["M6.6 11.6 L20.8 19.4", "M6.6 11.6 V19.6"], props: [FLOOR] },
  lean: { head: [3.6, 11.4], body: ["M6 13.2 L21 19.4", "M6 13.2 L9.2 19.6"], props: [FLOOR] },
  handstand: {
    head: [12, 15.6],
    body: ["M8.2 20.4 L9.6 12.4 H14.4 L15.8 20.4", "M12 12.4 V8.4", "M12 8.4 L10.8 2.4 M12 8.4 L13.2 2.4"],
    props: [FLOOR],
  },
  dip: {
    head: [12, 4.4],
    body: ["M8.4 12 L9.6 7 H14.4 L15.6 12", "M12 7 V14", "M12 14 L10.8 20 M12 14 L13.2 20"],
    props: ["M2.6 12 H8.4 M15.6 12 H21.4", "M4.4 12 V21 M19.6 12 V21"],
  },
  pullup: {
    head: [12, 8.2],
    body: ["M7.4 3.6 L9.4 10.8 H14.6 L16.6 3.6", "M12 10.8 V16.2", "M12 16.2 L10.9 21.6 M12 16.2 L13.1 21.6"],
    props: ["M3 3.6 H21"],
  },
  row: { head: [3.9, 9.2], body: ["M6.4 10.6 L21 18.8", "M6.4 10.6 L6.8 5.6"], props: ["M2.4 5.6 H12.4", FLOOR] },
  squat: {
    head: [9.4, 4.2],
    body: ["M10.6 6.6 L14.8 12.6", "M14.8 12.6 L8.8 13.2 L10 20 H7.2", "M10.8 7.8 L4.2 8.6"],
    props: [FLOOR],
  },
  lunge: {
    head: [11.6, 3.2],
    body: ["M11.6 5.6 V11.6", "M11.6 11.6 L6.8 12 V20 H4.6", "M11.6 11.6 L14.6 17.6 L19.4 20"],
    props: [FLOOR],
  },
  split: {
    head: [10, 3.2],
    body: ["M10 5.6 V11.4", "M10 11.4 L5.4 11.8 V20 H3.2", "M10 11.4 L12.8 17.2 L17.6 13.6"],
    props: ["M15.6 14.6 H21.6 M16.6 14.6 V21 M20.6 14.6 V21", FLOOR],
  },
  stepUp: {
    head: [14.2, 3.4],
    body: ["M14.4 5.8 L14.4 10.6", "M14.4 10.6 L10.2 10.8 L10 15 H7.8", "M14.4 10.6 L16 20.2", "M14.4 6.8 L12 10.2"],
    props: ["M4 16 H12.4 V21 M4 16 V21", FLOOR],
  },
  bridge: {
    head: [3.8, 18.4],
    body: ["M6.2 19.2 L13 13.6 L17.6 12 L18.6 19.6", "M6.8 19.6 H12"],
    props: [FLOOR],
  },
  legRaise: { head: [3.8, 18], body: ["M6.2 18.6 H14", "M14 18.6 L17.4 7.2"], props: [FLOOR] },
  hollow: { head: [5.4, 16.9], body: ["M8.2 15.8 Q13 20.4 20.8 13.4", "M8 15.2 L2.8 11.6"], props: [FLOOR] },
  plank: { head: [4.2, 11], body: ["M6.6 12.8 L21 19.4", "M6.8 12.8 V19.4 H10.4"], props: [FLOOR] },
  situp: {
    head: [17.8, 8.6],
    body: ["M14.6 19.4 L17.6 11.4", "M14.6 19.4 L10.2 13.6 L5.8 19.6", "M17 12.6 L13.4 15.4"],
    props: [FLOOR],
  },
  run: {
    head: [12.4, 3.6],
    body: ["M11.8 6 L13.6 11.6", "M13.6 11.6 L9.8 13.8 L10.2 19.6", "M13.6 11.6 L15.4 16.2 L19.4 16.8", "M12.4 7 L10 10.4 L7.6 9.4", "M12.4 7 L15.4 9.2 L16.4 11.6"],
  },
  stand: {
    head: [12, 3.4],
    body: ["M12 5.8 V12.6", "M12 12.6 L10.6 19.8 M12 12.6 L13.4 19.8", "M12 7 L9.8 12 M12 7 L14.2 12"],
    props: [FLOOR],
  },
  weights: { body: ["M6.8 12 H17.2"], heavy: ["M6.8 7.6 V16.4 M17.2 7.6 V16.4", "M3.8 9.6 V14.4 M20.2 9.6 V14.4"] },
};

const RULES: [RegExp, Pose][] = [
  [/leg raise|knee raise|flutter|dead bug|scissor/, "legRaise"],
  [/\bdips?\b/, "dip"],
  [/handstand/, "handstand"],
  [/planche|frog stand|\blean\b/, "lean"],
  [/(push|press)-?\s?ups?\b/, "pushup"],
  [/hollow|v-ups?\b|dragon flag|supermen|superman/, "hollow"],
  [/plank|bird dog|rollout|mountain climber/, "plank"],
  [/pull-?\s?ups?\b|chin-?\s?ups?\b|\bhang\b|front lever|pulldown|muscle-?\s?ups?\b/, "pullup"],
  [/\brows?\b|face pull/, "row"],
  [/sit-?\s?ups?\b|crunch|twist|l-sit|compression|pike ups?\b/, "situp"],
  [/step-?\s?ups?\b|box jump/, "stepUp"],
  [/split squat/, "split"],
  [/lunge/, "lunge"],
  [/squat|wall sit|leg press/, "squat"],
  [/bridge|hip thrust/, "bridge"],
  [/burpee|jumping jack|high knee|jump rope|skipping|\bhops?\b|\b(run|running|jog|jogging|sprints?)\b/, "run"],
  [/calf/, "stand"],
  [/\bpress\b|curl|raise|extension|\bfly(e|es|s)?\b|shrug|deadlift|kettlebell|crusher|pushdown|dumbbell|barbell/, "weights"],
];

const BY_GROUP: Record<string, Pose> = { push: "pushup", pull: "row", legs: "squat", core: "plank", cardio: "run" };

/** The pose a name reads as, or nothing when no rule knows it. */
export function poseIn(words: string): Pose | undefined {
  const w = words.toLowerCase();
  return RULES.find(([re]) => re.test(w))?.[1];
}

/** An exercise's figure: by its name first, then by its group, then a dumbbell. */
export function poseOf(e: { id: string; name: string; group?: string }): Pose {
  return poseIn(`${e.id} ${e.name}`) ?? BY_GROUP[e.group ?? ""] ?? "weights";
}
