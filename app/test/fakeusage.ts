export const USAGE_MODES = ["full", "calm", "empty", "unpriced", "failed", "out", "down", "slow", "old"] as const;
export type UsageMode = (typeof USAGE_MODES)[number];

type Rates = { id: string; name: string; word: string; state: string; cost: number; tokens: number; calls: number; every: number; models: [string, number][] };

const SERVICES: Rates[] = [
  { id: "claude", name: "Claude Code", word: "turn", state: "plan", cost: 0, tokens: 310_000, calls: 42, every: 1, models: [["claude-opus-5-5", 0.8], ["claude-haiku-5-5", 0.2]] },
  { id: "openrouter", name: "OpenRouter", word: "call", state: "exact", cost: 0.021, tokens: 52_000, calls: 190, every: 1, models: [["example/reader-small", 0.9], ["example/reader-large", 0.1]] },
  { id: "fireworks", name: "Fireworks", word: "call", state: "exact", cost: 0.6, tokens: 88_000, calls: 6, every: 5, models: [["example-brain", 1]] },
  { id: "groq", name: "Groq", word: "clip", state: "exact", cost: 0.004, tokens: 0, calls: 3, every: 3, models: [["whisper-large-v3-turbo", 1]] },
  { id: "cartesia", name: "Cartesia", word: "line", state: "credits", cost: 0, tokens: 0, calls: 8, every: 4, models: [["sonic-latest", 1]] },
  { id: "fish", name: "Fish Audio", word: "line", state: "exact", cost: 0.34, tokens: 0, calls: 60, every: 1, models: [["s3-pro", 1]] },
];

function wave(seed: number): number {
  const x = Math.sin(seed * 12.9898) * 43758.5453;
  return 0.15 + 1.5 * (x - Math.floor(x));
}
const round = (n: number) => Math.round(n * 1e6) / 1e6;

export function usageReport(days: number, mode: UsageMode = "full", now = Date.now() / 1000): unknown {
  const midnight = new Date(now * 1000).setHours(0, 0, 0, 0) / 1000;
  const hourly = days === 1;
  const start = hourly ? midnight : midnight - (days - 1) * 86400;
  const count = hourly ? Math.floor((now - midnight) / 3600) + 1 : days;
  const none = mode === "empty";
  const unpriced = mode === "unpriced";
  const used = none ? [] : SERVICES;

  const points = Array.from({ length: count }, (_, i) => {
    const at = hourly ? midnight + i * 3600 : start + i * 86400;
    const age = hourly ? i : days - 1 - i;
    const point = { at, cost: {} as Record<string, number>, tokens: {} as Record<string, number>, unpriced: [] as string[] };
    const quiet = hourly ? i < 7 || i === 13 : age % 11 === 6;
    used.forEach((s, n) => {
      if (quiet || (hourly ? (i + n) % Math.min(3, s.every + 1) === 1 && s.every > 1 : age % s.every !== 0)) return;
      const size = wave(n * 37 + age + 1) / (hourly ? 12 : 1);
      if (s.tokens) point.tokens[s.id] = Math.round(s.tokens * size);
      if (unpriced && (s.id === "openrouter" || s.id === "fireworks")) point.unpriced.push(s.id);
      if (s.cost && !(unpriced && (s.id === "fireworks" || (s.id === "openrouter" && age % 2)))) point.cost[s.id] = round(s.cost * size);
    });
    return point;
  });

  const sum = (id: string, key: "cost" | "tokens") => round(points.reduce((all, p) => all + (p[key][id] ?? 0), 0));
  const week = { label: "This week", left: mode === "out" ? 0.12 : 0.58, amount: null, unit: "percent", resets_at: midnight + 3 * 86400 + 32400, starts_at: midnight - 4 * 86400 + 32400, even: 0.43, renews: false, state: mode === "out" ? "near" : "ok" };
  const five = { label: "5 hour window", left: mode === "out" ? 0 : 0.31, amount: null, unit: "percent", resets_at: now + 2.2 * 3600, starts_at: now - 2.8 * 3600, even: 0.44, renews: false, state: mode === "out" ? "out" : "ok" };
  const credit = (label: string, left: number, max: number, unit: string, renews: boolean) => ({ label, left: left / max, amount: left, unit, resets_at: null, starts_at: null, even: null, renews, state: left <= 0 ? "out" : "ok" });
  const limits: Record<string, unknown[]> = {
    claude: [five, week],
    openrouter: mode === "failed" ? [] : [credit("Credit", 11.4, 14, "usd", true)],
    cartesia: [{ ...credit("Plan credits this period", mode === "out" ? 0 : 61_500, 100_000, "characters", false), resets_at: midnight + 9 * 86400, starts_at: midnight - 21 * 86400, even: 0.3 }],
    fish: [credit("Credit", 18.2, 30, "usd", true)],
  };

  const services = SERVICES.map((s) => {
    const broken = mode === "failed" && (s.id === "openrouter" || s.id === "fireworks");
    const cost = s.state !== "exact" ? null : unpriced && s.id === "fireworks" ? null : mode === "failed" && s.id === "fireworks" ? null : sum(s.id, "cost");
    const state = s.state !== "exact" ? s.state : cost === null ? "unknown" : unpriced && s.id === "openrouter" ? "at least" : "exact";
    const calls = none ? 0 : Math.max(1, Math.round((s.calls * count) / (hourly ? 24 : 1) / s.every));
    const shownLimits = none && s.id !== "claude" ? [] : mode === "calm" && s.id !== "claude" ? [] : (limits[s.id] ?? []);
    const money = state === "exact" || state === "at least" || state === "unknown";
    const extra = unpriced && s.id === "openrouter" ? 0.8 : 0;
    return {
      id: s.id,
      name: s.name,
      status: mode === "out" && (s.id === "claude" || s.id === "cartesia") ? "out" : "ok",
      error: broken ? (s.id === "openrouter" ? "answered 500" : "did not answer in time") : "",
      checked: broken && s.id === "fireworks" ? null : now - 5400,
      shown: {
        active: calls > 0 || (none && s.id === "claude"),
        counts: money,
        cost: none && money ? 0 : cost === null ? null : round(cost + extra),
        cost_state: state,
        plan_month: s.id === "claude" && !unpriced ? 100 : null,
        tokens: sum(s.id, "tokens"),
        calls,
        call_word: s.word,
        unplaced: extra,
        limits: shownLimits,
        balance: mode === "calm" && s.id === "fish" ? { amount: 18.2, unit: "usd" } : null,
        models: none ? [] : [...s.models.map(([model, share]) => ({ model, calls: Math.max(1, Math.round(calls * share)), tokens: Math.round(sum(s.id, "tokens") * share), cost: cost === null ? null : round(cost * share), cost_state: state })), ...(extra ? [{ model: null, calls: 0, tokens: 0, cost: extra, cost_state: "exact" }] : [])],
      },
    };
  });
  const active = services.filter((s) => s.shown.active);
  const money = active.filter((s) => s.shown.counts);
  const known = money.filter((s) => s.shown.cost !== null);
  return {
    services,
    free: [],
    generated: now,
    days,
    total: {
      cost: known.length || !money.length ? round(known.reduce((all, s) => all + (s.shown.cost ?? 0), 0)) : null,
      cost_state: money.every((s) => s.shown.cost_state === "exact") ? "exact" : "at least",
      plan_month: unpriced ? null : 100,
      plan_unknown: unpriced,
      tokens: active.reduce((all, s) => all + s.shown.tokens, 0),
      calls: active.reduce((all, s) => all + s.shown.calls, 0),
    },
    chart: { step: hourly ? "hour" : "day", start, end: midnight + 86400, points, unplaced: unpriced ? 0.8 : 0 },
  };
}
