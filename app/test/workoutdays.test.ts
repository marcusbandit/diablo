import { describe, expect, test } from "bun:test";

import { exercisesIn, minutesOf, type Move, progress, readWorkoutHistory, repsOf, setsByGroup, total, trained, weekly, type WorkoutDay } from "../src/workoutdays";

const move = (id: string, sets: number[], more: Partial<Move> = {}): Move => ({ id, name: id, group: "push", timed: false, sets, kg: sets.map(() => null), kinds: (more.kg ?? sets.map(() => null)).map((kg) => (kg ? "total" : null)), ...more });
const day = (iso: string, moves: Move[] = [], minutes = 0): WorkoutDay => ({ day: iso, moves, trainings: minutes ? [{ what: "climbing", minutes, effort: null }] : [] });

const days = [
  day("2026-03-01", [move("dips", [5, 4])]),
  day("2026-03-02"),
  day("2026-03-04", [move("dips", [6, 6, 5], { kg: [null, 5, 2.5] }), move("plank", [40, 30], { group: "core", timed: true })], 90),
  day("2026-03-09", [move("stretch", [60], { group: "other" })]),
];

describe("training over time", () => {
  test("sets are counted by group and add up", () => {
    const counts = setsByGroup(days);
    expect(counts).toEqual({ push: 5, pull: 0, legs: 0, core: 2, cardio: 0, other: 1 });
    expect(total(counts)).toBe(8);
  });

  test("seconds and unknown moves never count as reps", () => {
    expect(repsOf(days)).toBe(5 + 4 + 6 + 6 + 5);
    expect(minutesOf(days)).toBe(90);
    expect(days.map(trained)).toEqual([true, false, true, true]);
  });

  test("progress takes the best set of each day he did it", () => {
    expect(progress(days, "dips")).toEqual([{ day: "2026-03-01", best: 5, total: 9, kg: null, kind: null }, { day: "2026-03-04", best: 6, total: 17, kg: 5, kind: "total" }]);
    expect(progress(days, "squats")).toEqual([]);
    expect(exercisesIn(days).map((e) => [e.id, e.days])).toEqual([["dips", 2], ["stretch", 1], ["plank", 1]]);
  });

  test("a best set's weight is its own, and an assisted set is only the best when there is no other", () => {
    const best = (sets: number[], kg: (number | null)[], kinds: Move["kinds"]) => progress([day("2026-03-01", [move("dips", sets, { kg, kinds })])], "dips")[0];
    expect(best([12, 5], [null, 20], [null, "added"])).toMatchObject({ best: 12, kg: null, kind: null });
    expect(best([10, 6], [25, null], ["assisted", null])).toMatchObject({ best: 6, kg: null });
    expect(best([8, 8], [30, 15], ["assisted", "assisted"])).toMatchObject({ best: 8, kg: 15, kind: "assisted" });
  });

  test("weeks run Monday to Sunday, and one before the log began is unknown while an idle one is zero", () => {
    const weeks = weekly({ today: "2026-03-18", first: "2026-03-01", days }, "2026-02-17", "2026-03-18");
    expect(weeks.map((w) => w.from)).toEqual(["2026-02-16", "2026-02-23", "2026-03-02", "2026-03-09", "2026-03-16"]);
    expect(weeks.map((w) => w.counts && total(w.counts))).toEqual([null, 2, 5, 1, 0]);
  });

  test("the hub's answer is read and odd values dropped", () => {
    const h = readWorkoutHistory({
      today: "2026-03-10", first: "2026-03-09",
      days: [{ day: "2026-03-09", moves: [{ id: "dips", name: "Dips", group: "push", sets: [5, 0, "x", 4] }, { id: "odd", group: "wings", sets: [3] }, { id: "empty", sets: [] }], trainings: [{ what: "run", minutes: 30, effort: "?" }, { minutes: 0 }] }, { day: 4 }],
    })!;
    expect(h.days).toEqual([{ day: "2026-03-09", moves: [move("dips", [5, 4], { name: "Dips" }), move("odd", [3], { group: "other" })], trainings: [{ what: "run", minutes: 30, effort: null }] }]);
    expect(readWorkoutHistory({ today: "x", days: [] })).toBeNull();
  });
});
