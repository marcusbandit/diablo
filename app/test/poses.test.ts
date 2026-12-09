import { describe, expect, test } from "bun:test";

import { GLYPHS, poseIn, poseOf } from "../src/poses";
import type { Exercise } from "../src/workout";
import library from "./exercises.json";

const all = library as Exercise[];
const pose = (name: string, group = "") => poseOf({ id: name.toLowerCase(), name, group });

describe("exercise figures", () => {
  test("the picker's usual moves each get their own figure", () => {
    expect(pose("Dips", "push")).toBe("dip");
    expect(pose("Hollow hold", "core")).toBe("hollow");
    expect(pose("Pseudo planche push-ups", "push")).toBe("lean");
    expect(pose("Lying leg raises", "core")).toBe("legRaise");
    expect(pose("Push-ups", "push")).toBe("pushup");
    expect(pose("Wide push-ups", "push")).toBe("pushup");
    expect(pose("Inverted rows", "pull")).toBe("row");
    expect(pose("Bulgarian split squats", "legs")).toBe("split");
    expect(pose("Step-ups", "legs")).toBe("stepUp");
    expect(pose("Planche lean", "push")).toBe("lean");
    expect(pose("Squats", "legs")).toBe("squat");
    expect(pose("Handstand push-ups", "push")).toBe("handstand");
    expect(pose("Pull-ups", "pull")).toBe("pullup");
  });

  test("every exercise in the library is known by name", () => {
    const unknown = all.filter((e) => !poseIn(`${e.id} ${e.name}`)).map((e) => e.name);
    expect(unknown).toEqual([]);
  });

  test("a custom exercise falls back to its group, then to a dumbbell", () => {
    expect(pose("Tire flips", "legs")).toBe("squat");
    expect(pose("Rope climb", "pull")).toBe("row");
    expect(pose("Rope climb")).toBe("weights");
  });

  test("a loose word in a custom name does not pick the wrong figure", () => {
    expect(pose("Press-ups", "push")).toBe("pushup");
    expect(pose("Wall walks", "push")).toBe("pushup");
    expect(pose("Leg swings", "legs")).toBe("squat");
    expect(pose("Butterfly kicks", "core")).toBe("plank");
    expect(pose("Kettlebell swings", "cardio")).toBe("weights");
    expect(pose("Chest flyes", "push")).toBe("weights");
  });

  test("every figure has strokes to draw", () => {
    for (const g of Object.values(GLYPHS)) expect(g.body.length).toBeGreaterThan(0);
  });
});
