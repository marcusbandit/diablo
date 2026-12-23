import { expect, test } from "bun:test";

import { across, compact, costText, heightOn, logScale, meterLook, modelRows, money, overLook, pace, parseLeft, planText, ranked, readUsage, runs, type Service, slots, stillToday, stopped, tintOf, ticks, tightest, underSpan, type Usage } from "../src/usage";
import { Hub } from "../src/engine/hub";
import { CODE, FakeHub } from "./fakehub";
import { usageReport } from "./fakeusage";
import { color, overuse, service as tints } from "../src/tokens";

const NOON = new Date(2026, 11, 9, 12, 30).getTime() / 1000;
const read = (days: number, mode: Parameters<typeof usageReport>[1] = "full", now = NOON): Usage => {
  const got = readUsage(usageReport(days, mode, now));
  if (!got) throw new Error("not read");
  return got;
};
const of = (u: Usage, id: string) => u.services.find((s) => s.id === id) as Service;

test("an answer that does not say what its numbers mean is no report", () => {
  for (const body of [null, {}, { services: [] }, { services: [], total: null, chart: null }, "x"]) expect(readUsage(body)).toBeNull();
});

test("a service with nothing to show is left out", () => {
  expect(read(7, "empty").services.map((s) => s.id)).toEqual(["claude"]);
});

test("a cost says how far it is known, and an unknown one is never zero", () => {
  expect(costText(4.2, "exact")).toBe("$4.20");
  expect(costText(4.2, "at least")).toContain("$4.20");
  expect(costText(4.2, "at least")).not.toBe("$4.20");
  for (const text of [costText(null, "unknown"), costText(null, "credits")]) expect(text).not.toContain("$");
});

test("money keeps a cent and less readable", () => {
  expect([0, 0.0031, 0.01, 4.2, 1234.5].map(money)).toEqual(["$0.00", "$0.0031", "$0.01", "$4.20", "$1,235"]);
});

test("the flat plan is its monthly price and leads the list", () => {
  const u = read(30);
  expect(planText(100)).toContain("$100");
  expect(planText(null)).not.toContain("$");
  expect(ranked(u.services, "cost")[0].id).toBe("claude");
  expect(of(u, "claude").cost).toBeNull();
  expect(slots(u.chart, u.services, "cost").flatMap((s) => s.parts).some((p) => p.service.id === "claude")).toBe(false);
  expect(modelRows(u.services, "cost").some((m) => m.service.id === "claude")).toBe(false);
  expect(modelRows(u.services, "tokens").some((m) => m.service.id === "claude")).toBe(true);
});

test("each span has a point per hour or day, and no point carries the ones before it", () => {
  for (const [days, count] of [[1, 13], [7, 7], [30, 30], [90, 90]]) {
    const u = read(days);
    const list = slots(u.chart, u.services, "cost");
    expect(list.length).toBe(count);
    expect(list.reduce((sum, s) => sum + s.total, 0)).toBeCloseTo(u.total.cost ?? 0, 3);
  }
});

test("a call without a price is marked in its own day", () => {
  const u = read(7, "unpriced");
  const last = slots(u.chart, u.services, "cost").at(-1);
  expect(last?.state).toBe("at least");
  expect(last?.parts.filter((p) => p.unpriced).map((p) => p.service.id).sort()).toEqual(["fireworks", "openrouter"]);
  const only = slots(u.chart, [of(u, "fireworks")], "cost").at(-1);
  expect([only?.state, only?.total]).toEqual(["unknown", 0]);
});

test("the axis is logarithmic and shows a cent", () => {
  const u = read(30);
  const scale = logScale(slots(u.chart, u.services, "cost"), "cost");
  if (!scale) throw new Error("no scale");
  expect(scale.marks.map((m) => m.text)).toContain("$0.01");
  expect(heightOn(0, scale)).toBe(0);
  expect(heightOn(0.01, scale)).toBeGreaterThan(0.05);
  const step = heightOn(0.1, scale) - heightOn(0.01, scale);
  expect(heightOn(1, scale) - heightOn(0.1, scale)).toBeCloseTo(step, 9);
  expect(Math.max(...scale.marks.map((m) => m.at))).toBeCloseTo(1, 9);
  expect(scale.marks.map((m) => m.text)).not.toContain("$0.0001");
  expect(heightOn(0.000001, scale)).toBeGreaterThan(0);
  expect(logScale([], "cost")).toBeNull();
});

test("today's hours sit within the whole day", () => {
  const u = read(1);
  expect(across(u.chart, 0)).toBeCloseTo(0.5 / 24, 5);
  expect(across(u.chart, 12)).toBeCloseTo(12.5 / 24, 5);
  expect(ticks(u.chart, 5).map((t) => t.text)).toEqual(["00:00", "06:00", "12:00", "18:00", "24:00"]);
  expect(slots(u.chart, u.services, "cost").at(-1)?.name).toContain("12:00");
});

test("the last day always has its name and the names fit the room", () => {
  for (const days of [7, 30, 90]) {
    const names = ticks(read(days).chart, 5);
    expect(names.at(-1)?.at).toBe(1);
    expect(names.length).toBeLessThanOrEqual(5);
  }
});

test("a line joins only neighbours that both used something", () => {
  expect(runs([0, 0, 3, 0, 0, 1, 2])).toEqual([[2, 2], [5, 6]]);
  expect(runs([0, 0])).toEqual([]);
});

test("the pace is told only for a limit with a period, and the tightest one leads", () => {
  const u = read(1);
  const [daily, week] = of(u, "claude").limits;
  expect([pace(daily), pace(week)]).toEqual(["fast", "slow"]);
  expect(pace(of(u, "fish").limits[0])).toBeNull();
  expect(tightest(u)?.limit.label).toBe("This week");
});

test("the fake hub answers the report the page reads", async () => {
  const hub = new FakeHub();
  try {
    const paired = (await (await fetch(`${hub.base}/v1/pair`, { method: "POST", body: JSON.stringify({ code: CODE, name: "test" }) })).json()) as { token: string };
    const ask = () => fetch(`${hub.base}/v1/usage?days=7`, { headers: { "X-Diablo-Token": paired.token } });
    expect(readUsage(await (await ask()).json())?.days).toBe(7);
    hub.usage = "down";
    expect((await ask()).status).toBe(503);
  } finally {
    hub.stop();
  }
});

test("a problem the hub sends is kept, also for a service with nothing used, which is left out of the costs", () => {
  const u = read(7, "setup");
  expect(of(u, "fish").setup?.link?.url).toBe("https://fish.audio/app/api-keys/");
  expect([of(u, "fish").limits, of(u, "fish").balance, of(u, "fish").figure]).toEqual([[], null, null]);
  expect(of(u, "openrouter").setup?.steps).toEqual([]);
  expect([of(u, "groq").active, of(u, "groq").setup?.code]).toEqual([false, "no_key"]);
  expect(ranked(u.services, "cost").map((s) => s.id)).not.toContain("groq");
  expect(modelRows(u.services, "tokens").map((m) => m.service.id)).not.toContain("groq");
  expect(of(u, "cartesia").figure).toMatchObject({ live: false, editable: true, set: false });
});

test("what is typed as left is a number, zero or more", () => {
  expect(["0", " 40000 ", "40,000", "40 000", "1.234.567", "12,5"].map(parseLeft)).toEqual([0, 40000, 40000, 40000, 1234567, 12.5]);
  for (const bad of ["", "-1", "abc", "1e5", "40k", "1..2", "NaN", "Infinity"]) expect(parseLeft(bad)).toBeNull();
});

test("setting, clearing and checking again reach the hub with the token", async () => {
  const hub = new FakeHub();
  try {
    const paired = (await (await fetch(`${hub.base}/v1/pair`, { method: "POST", body: JSON.stringify({ code: CODE, name: "test" }) })).json()) as { token: string };
    const api = new Hub(hub.base, paired.token, fetch);
    hub.usage = "setup";
    const got = async () => readUsage(await api.usage(7)) as Usage;
    await api.setUsageLeft("cartesia", 1200);
    expect(of(await got(), "cartesia").figure).toMatchObject({ left: 1200, set: true });
    await api.setUsageLeft("cartesia", null);
    expect(of(await got(), "cartesia").figure).toMatchObject({ left: 61_500, set: false, since: null });
    await api.checkUsage("fish");
    expect(of(await got(), "fish").setup).toBeNull();
    await expect(new Hub(hub.base, "wrong", fetch).setUsageLeft("cartesia", 1)).rejects.toThrow();
  } finally {
    hub.stop();
  }
});

test("a count rounds up into the next unit", () => {
  expect([999, 1000, 999_400, 999_600, 999_600_000].map(compact)).toEqual(["999", "1k", "999k", "1M", "1B"]);
});

test("a cost kept past midnight is not today's any more", () => {
  const u = read(1);
  expect(stillToday(u, NOON * 1000)).toBe(u);
  expect(stillToday(u, (NOON + 12 * 3600) * 1000)).toBeNull();
  expect(stillToday(null, NOON * 1000)).toBeNull();
  const old = (NOON + 12 * 3600) * 1000;
  expect(underSpan({ ...u, days: 1 }, NOON * 1000)).toBe(true);
  expect(underSpan({ ...u, days: 1 }, old)).toBe(false);
  expect(underSpan({ ...u, days: 7 }, old)).toBe(true);
});

test("the daily share sits right above the week, and a hub that does not know it yet is read too", () => {
  const [daily, week] = of(read(1), "claude").limits;
  expect([daily.label, daily.derived, daily.overuse, week.label, week.derived]).toEqual(["Daily", true, 0, "This week", false]);
  expect(daily.resets).toBe(new Date(2026, 11, 10, 5).getTime() / 1000);
  const old = usageReport(1) as { services: { shown: { limits: Record<string, unknown>[] } }[] };
  for (const l of old.services.flatMap((s) => s.shown.limits)) {
    delete l.derived;
    delete l.overuse;
  }
  expect(readUsage(old)?.services.flatMap((s) => s.limits).every((l) => !l.derived && l.overuse === 0)).toBe(true);
});

test("an overrun day is a minus figure, and never the limit the den warns about", () => {
  const u = read(1, "over");
  const [daily] = of(u, "claude").limits;
  expect([daily.left, overLook(daily.overuse)?.text, pace(daily)]).toEqual([0, "-40%", null]);
  expect(tightest(u)?.limit.label).toBe("This week");
});

test("a day's share that is gone to the last percent is on no pace", () => {
  const [daily] = of(read(1), "claude").limits;
  expect(pace({ ...daily, left: 0, overuse: 0, even: 0.5 })).toBeNull();
});

test("a service that refuses calls while its listed limits have room is stopped", () => {
  const claude = of(read(1), "claude");
  expect(stopped(claude)).toBe(false);
  expect(stopped({ ...claude, status: "out" })).toBe(true);
  expect(stopped(of(read(1, "out"), "cartesia"))).toBe(false);
  expect(stopped({ ...claude, status: "out", limits: [] })).toBe(true);
});

test("an overrun bar fills red from the right, a tone darker for each day over, as banditshell draws it", () => {
  expect(overLook(0)).toBeNull();
  expect(overLook(0.4)).toEqual({ text: "-40%", ink: overuse[0], share: 0.4, fill: overuse[0], track: null });
  expect(overLook(1)).toMatchObject({ text: "-100%", share: 1, fill: overuse[0], track: null });
  expect(overLook(1.8)).toMatchObject({ text: "-180%", ink: overuse[0], fill: overuse[1], track: overuse[0] });
  expect(overLook(1.8)?.share).toBeCloseTo(0.8, 9);
  expect(overLook(6.5)).toMatchObject({ fill: overuse[5], track: overuse[5] });
  expect(overLook(0.004)?.text).toBe("0%");
});

test("a bar wears its service's colour, and a warning rides on an outline and not on the fill", () => {
  const ids = ["claude", "openrouter", "fireworks", "groq", "cartesia", "fish"];
  for (const id of ids) {
    expect(meterLook(id, "ok")).toMatchObject({ fill: tints[id], edge: null });
    expect(tintOf(id)).toBe(tints[id]);
    for (const state of ["near", "out"] as const) expect(meterLook(id, state)).toMatchObject({ fill: tints[id], edge: color.attention });
  }
  expect(new Set(ids.map((id) => meterLook(id, "ok").fill)).size).toBe(ids.length);
  expect(tintOf("unknown")).toBe(color.sub);
});

function contrast(a: string, b: string): number {
  const light = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test("every bar colour stands out from the track it fills, and the pace mark from every bar", () => {
  for (const [id, fill] of Object.entries(tints)) {
    expect(contrast(fill, color.press)).toBeGreaterThanOrEqual(3);
    expect(contrast(fill, color.raised)).toBeGreaterThanOrEqual(3);
    const look = meterLook(id, "ok");
    expect(contrast(look.tick, look.tickEdge)).toBeGreaterThanOrEqual(7);
    expect(contrast(look.tickEdge, fill)).toBeGreaterThanOrEqual(3);
  }
  expect(contrast(color.attention, color.raised)).toBeGreaterThanOrEqual(3);
});
