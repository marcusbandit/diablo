import { describe, expect, test } from "bun:test";

import { parseFlight, shortDate, toneOf, worst } from "../src/flight";
import { flightBlock } from "./fakehub";

describe("a flight block", () => {
  test("reads a two leg booking with its notices", () => {
    const f = parseFlight(flightBlock());
    expect(f.booking).toBe("ABC123");
    expect(f.passengers).toEqual(["Alex Example", "Sam Example"]);
    expect(f.legs.map((l) => `${l.from.code}-${l.to.code}`)).toEqual(["OSL-LIS", "LIS-OSL"]);
    expect(f.status).toBe("cancelled");
    expect(f.notices[0].options.map((o) => o.label)).toEqual(["Rebook free", "Refund"]);
  });

  test("takes the worst leg status when the booking has none", () => {
    const f = parseFlight({ legs: [{ from: "OSL", to: "LIS", status: "changed" }, { from: "LIS", to: "OSL", status: "on_time" }] });
    expect(f.status).toBe("changed");
    expect(parseFlight({ status: "on_time", legs: [{ from: "OSL", to: "LIS", status: "cancelled" }] }).status).toBe("cancelled");
    expect(worst(["on_time", "delayed", "changed"])).toBe("delayed");
    expect(worst([])).toBe("");
  });

  test("drops legs without two codes, unknown statuses and unsafe links", () => {
    const f = parseFlight({
      status: "boarding",
      legs: [{ from: "osl" }, { from: "osl", to: "lis" }],
      notices: [{}, { text: "Gate moved", tone: "loud", options: [{ label: "Open", url: "javascript:void 0" }, { url: "https://example.com" }] }],
    });
    expect(f.legs).toHaveLength(1);
    expect(f.legs[0].from.code).toBe("OSL");
    expect(f.status).toBe("");
    expect(f.notices).toEqual([{ title: "", text: "Gate moved", tone: "warn", deadline: "", options: [{ label: "Open", url: "", say: "" }] }]);
  });

  test("counts the days an arrival lands after its departure", () => {
    const f = parseFlight({ legs: [{ from: "OSL", to: "NRT", date: "2026-12-30", arrive_date: "2027-01-01" }, { from: "NRT", to: "OSL", date: "2027-01-09" }] });
    expect(f.legs.map((l) => l.later)).toEqual([2, 0]);
    expect(parseFlight({ legs: [{ from: "NRT", to: "HNL", date: "2026-12-12", arrive_date: "2026-12-11" }] }).legs[0].later).toBe(-1);
  });

  test("prints dates short and leaves other text alone", () => {
    expect(shortDate("2026-12-12")).toBe("Sat 12 Dec");
    expect(shortDate("2027-01-01")).toBe("Fri 1 Jan");
    expect(shortDate("next Friday")).toBe("next Friday");
  });

  test("draws cancelled loud, changed and delayed as a warning", () => {
    expect(toneOf("cancelled")).toBe("fail");
    expect(toneOf("changed")).toBe("warn");
    expect(toneOf("delayed")).toBe("warn");
    expect(toneOf("on_time")).toBe("ok");
  });
});
