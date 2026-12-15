export const USAGE_MODES = ["full", "calm", "empty", "unpriced", "failed", "out", "down", "slow", "old", "setup", "weekly"] as const;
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

export type UsageFixes = { left: number | null; since: number | null; allowed: boolean };

const page = (url: string, label: string) => ({ label, url });
const FISH_PERMISSION = {
  code: "no_permission",
  message: "Can't read your Fish Audio balance. Your API key is missing the billing permission.",
  steps: ["Open Fish Audio's API Keys page and sign in.", "Edit the API key Diablo uses.", "Tick billing:read (only a team owner or admin can do this).", "Save your changes.", "Come back and tap Check again."],
  link: page("https://fish.audio/app/api-keys/", "Open Fish Audio API Keys"),
};
const CARTESIA_ADMIN = {
  code: "no_permission",
  message: "Can't read your Cartesia usage. Cartesia only shares usage with an admin key.",
  steps: ["Open Cartesia's admin keys page and sign in.", "Create an admin key.", "Add it in Diablo's settings as usage.cartesia.admin_key.", "Come back and tap Check again."],
  link: page("https://play.cartesia.ai/keys/admin", "Open Cartesia admin keys"),
};
const OUTAGE = { code: "unreachable", message: "Couldn't reach OpenRouter right now. Try again in a moment.", steps: [], link: null };

function withSetup(s: { id: string; shown: Record<string, unknown> }, fixes: UsageFixes, now: number) {
  const live = (left: number, unit: string) => ({ live: true, left, unit, since: null, set: false, editable: false });
  if (s.id === "fish") return fixes.allowed ? { figure: live(18.2, "usd") } : { limits: [], balance: null, figure: null, setup: FISH_PERMISSION };
  if (s.id === "cartesia") {
    const left = fixes.left ?? 61_500;
    const figure = { live: false, left, unit: "characters", since: fixes.since, set: fixes.left !== null, editable: true };
    const limit = (s.shown.limits as Record<string, unknown>[])[0];
    return { figure, setup: CARTESIA_ADMIN, limits: [{ ...limit, left: Math.min(1, left / 100_000), amount: left }] };
  }
  if (s.id === "openrouter") return { figure: live(11.4, "usd"), setup: OUTAGE };
  if (s.id === "claude") return { figure: { live: true, left: null, unit: "percent", since: null, set: false, editable: false } };
  if (s.id === "groq") {
    return {
      active: false,
      limits: [],
      setup: { code: "no_key", message: "No Groq key is set yet. Add one to use Groq.", steps: ["Open Groq's API Keys page and sign in.", "Create a new API key.", "Add it in Diablo's settings as transcription_api_key.", "Come back and tap Check again."], link: page("https://console.groq.com/keys", "Open Groq API Keys") },
    };
  }
  return {};
}

export function usageReport(days: number, mode: UsageMode = "full", now = Date.now() / 1000, fixes: UsageFixes = { left: null, since: null, allowed: false }): unknown {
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
    claude: mode === "weekly" ? [week] : [five, week],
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
        unread: mode === "weekly" && s.id === "claude" ? [{ name: "five_hour", label: "5 hour window" }] : [],
        balance: mode === "calm" && s.id === "fish" ? { amount: 18.2, unit: "usd" } : null,
        models: none ? [] : [...s.models.map(([model, share]) => ({ model, calls: Math.max(1, Math.round(calls * share)), tokens: Math.round(sum(s.id, "tokens") * share), cost: cost === null ? null : round(cost * share), cost_state: state })), ...(extra ? [{ model: null, calls: 0, tokens: 0, cost: extra, cost_state: "exact" }] : [])],
      },
    };
  });
  if (mode === "setup") for (const s of services) Object.assign(s.shown, withSetup(s, fixes, now));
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
