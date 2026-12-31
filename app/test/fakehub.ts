// A hub that answers the calls the engine makes, in memory, on a free local port. Every value in
// it is invented.
import { readFileSync } from "node:fs";

import type { Server } from "bun";

import type { ApprovalRule, Attached, Block, ClaudeAuth, BusyTurn, FactSource, LoadSnapshot, MemoryFact, Message, Need, Question, Reminder, Section, Stage, Talk, Task, Trip } from "../src/engine/wire";

import { NO_WORDS } from "../src/engine/wire";
import library from "./exercises.json";
import { eaten, readProduct, type Unit } from "../src/products";
import { type FakeBody, fakeFoods, fakeGoals, type FakeTargets } from "./fakegoals";
import { type FakeMeal, fakeMeals, mealDays, workoutHistory } from "./fakehistory";
import { type UsageFixes, type UsageMode, usageReport } from "./fakeusage";

export const CODE = "ABCD-EFGH";

export const section = (id: string, name: string, position: number): Section => ({
  id,
  name,
  icon: "flame",
  accent: "#ff4d2e",
  brief: "",
  position,
  hidden: false,
  deleted: false,
  updated: 0,
});

type FakeProduct = {
  id: number; code: string | null; name: string; brand: string; basis: string; serving: { amount: number; unit: string } | null; pack: { amount: number; unit: string } | null;
  values: Record<string, number>; source: string; source_title: string | null; link: string | null; units: string[]; missing: string[];
};

/** 5700000000011 is whole, 5700000000028 lacks its fat and salt, 5700000000035 is a drink. Any other code is unknown. */
const fakeProducts = (): FakeProduct[] => {
  const off = { source: "openfoodfacts", source_title: "Open Food Facts", link: "https://world.openfoodfacts.org/" };
  return [
    { id: 1, code: "5700000000011", name: "Vanilla skyr", brand: "Example Dairy", basis: "g", serving: { amount: 150, unit: "g" }, pack: { amount: 450, unit: "g" }, values: { kcal: 63, protein_g: 10.6, carbs_g: 4.1, sugar_g: 3.9, fat_g: 0.2, saturated_fat_g: 0.1, fibre_g: 0, salt_g: 0.1, calcium_mg: 130 }, ...off, units: ["serving", "g", "pack"], missing: [] },
    { id: 2, code: "5700000000028", name: "Oat biscuits", brand: "Example Bakery", basis: "g", serving: null, pack: { amount: 300, unit: "g" }, values: { kcal: 455, protein_g: 7.8, carbs_g: 64, sugar_g: 21 }, ...off, units: ["g", "pack"], missing: ["fat_g"] },
    { id: 3, code: "5700000000035", name: "Orange juice", brand: "", basis: "ml", serving: { amount: 200, unit: "ml" }, pack: { amount: 1000, unit: "ml" }, values: { kcal: 43, protein_g: 0.7, carbs_g: 9.2, sugar_g: 8.9, fat_g: 0.1, saturated_fat_g: 0, salt_g: 0 }, ...off, units: ["serving", "ml", "pack"], missing: [] },
  ];
};

const STAGES: Stage[] = ["mentioned", "learned", "confirmed", "let_go"];
const STAGE_LABEL: Record<Stage, string> = { mentioned: "Mentioned once", learned: "Learned", confirmed: "Confirmed", let_go: "Let go" };
const REASON_LABEL: Record<string, string> = { replaced: "Replaced", stale: "No longer true", contradicted: "Never true" };

/** A fact as the hub sends it, worked out from a few marks the way hub/memory.py does. */
export function fact(id: number, text: string, marks: { heard?: number; told?: boolean; edited?: number | null; let_go?: number | null; reason?: string | null; replaced_by?: number | null; ts?: number; sources?: number[] } = {}): MemoryFact {
  const f = { heard: 1, told: false, edited: null, let_go: null, reason: null, replaced_by: null, ts: 1, sources: [], ...marks };
  return restage({ id, text, tags: [], stage: "mentioned", stage_label: "", about: "", reason_label: null, ...f });
}

function restage(f: MemoryFact): MemoryFact {
  const stage: Stage = f.let_go ? "let_go" : f.told ? "confirmed" : f.heard >= 2 ? "learned" : "mentioned";
  const about = stage === "let_go" ? (REASON_LABEL[f.reason ?? ""] ?? "Let go") : f.edited ? "You wrote this" : stage === "confirmed" ? "You told me" : f.heard <= 1 ? "Heard once" : `Heard ${f.heard} times`;
  return { ...f, stage, stage_label: STAGE_LABEL[stage], about, reason_label: f.reason ? (REASON_LABEL[f.reason] ?? null) : null };
}

/** A load snapshot at one level, with invented numbers for a small four core box. */
export function loadSnapshot(level: LoadSnapshot["level"]): LoadSnapshot {
  return {
    at: Date.now() / 1000,
    level,
    why: level === "calm" ? [] : ["memory"],
    role: "primary",
    lag_ms: 12,
    hub: { turns: 2, sessions: 3, subagents: 1, watched_threads: 4, processes: 14, memory_mb: 820, claude: 3, mcp: 6, box_processes: 212, restarts: { day: 2, last_at: null, last_reason: "" } },
    box: { cores: 4, load: [1.4, 1.3, 1.6], cpu_pressure: 3, memory_total_mb: 3778, memory_available_mb: level === "overloaded" ? 180 : 2200, swap_total_mb: 1889, swap_used_mb: 70 },
  };
}

/** An accent phrase from kana with their heights, such as "い0 ぬ1". */
const phrase = (steps: string, drop = false) => ({ moras: steps.split(" ").map((s) => [s.slice(0, -1), Number(s.slice(-1))]), drop });

/** How he said a line as hub/parts/practice/accent_lesson.py draws it, from a made voice: a fall too many, and the next try. */
const FELL = [{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": false, "his": [[[0.94, 0.91]], [[0.15, 1.2], [0.52, 1.64], [0.83, 1.46]], [[0.02, 1.0], [0.53, 0.24], [0.82, -0.0]], [[0.62, 0.07], [0.78, 0.03]]], "held": [0.15, 0.13, 0.11, 0.2], "off": [2, 3]}];
const FLAT = [{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": false, "his": [[[0.94, 0.38]], [[0.15, 0.67], [0.52, 1.12], [0.83, 1.06]], [[0.53, 1.03], [0.82, 0.94]], [[0.62, 0.94], [0.86, 0.97]]], "held": [0.15, 0.13, 0.11, 0.2], "off": []}];
const WHOLE = [{"moras": [["きょ", 1], ["う", 0], ["と", 0], ["は", 0]], "drop": false, "his": [[[0.25, 0.9], [0.75, 1.02]], [[0.25, -0.05], [0.75, 0.04]], [[0.25, 0.05], [0.75, -0.17]], [[0.25, -0.19], [0.75, 0.13]]], "held": [0.14, 0.14, 0.14, 0.14], "off": []}, {"moras": [["あ", 0], ["し", 1], ["た", 1]], "drop": false, "his": [[[0.25, -0.1], [0.75, -0.11]], [[0.3, 0.35], [0.7, 0.15]], [[0.3, 0.05], [0.7, -0.05]]], "held": [0.14, 0.14, 0.14], "off": [1, 2]}, {"moras": [["あ", 1], ["め", 0], ["が", 0]], "drop": false, "his": [[[0.25, 1.06], [0.75, 0.86]], [[0.25, 0.05], [0.75, 0.15]], [[0.25, 0.01], [0.75, 0.1]]], "held": [0.14, 0.14, 0.14], "off": []}, {"moras": [["ふ", 0], ["り", 1], ["ま", 1], ["す", 0]], "drop": false, "his": [[[0.25, 0.07], [0.75, -0.17]], [[0.25, 1.1], [0.75, 1.04]], [[0.25, 0.92], [0.75, 0.81]], [[0.25, 0.15], [0.75, -0.01]]], "held": [0.14, 0.14, 0.14, 0.14], "off": []}];

/** Japanese practice with a handful of fixed questions, judged by a plain match. */
export class FakeCoach {
  on = false;
  paused = false;
  at = 0;
  right = 0;
  missed = 0;
  last: { right: number; missed: number; at?: number; seconds?: number; moved?: { word: string; reading: string; meaning: string; from: string; to: string }[] } | null = null;
  lines: { id: number; ts: number; role: string; text: string; verdict: string }[] = [];
  was: object | null = null;
  /** How each answered question went, in order. */
  results: string[] = [];
  /** The planned number of questions, null for open ended. */
  size: number | null = 10;
  started = 0;
  hinted = false;
  moved: { word: string; reading: string; meaning: string; from: string; to: string }[] = [];
  /** The active language profile, as GET /v1/coach names it; null leaves it out, as an older hub does. */
  language: object | null = { code: "ja", name: "Japanese", pitch_standard: "Tokyo", reading_aid: "furigana" };
  /** Words added from elsewhere (POST /v1/coach/words/add). */
  added: { word: string; reading: string; meaning: string }[] = [];
  settings = {
    language: { value: "ja", options: [{ code: "ja", name: "Japanese" }, { code: "es", name: "Spanish" }] },
    level: { value: 2, max: 5, samples: ["Good morning, sir.", "Good morning, sir. おはよう.", "おはよう, sir. The weather is fine.", "おはようございます. 天気がいいですね, sir.", "おはようございます. 今日はいい天気ですね.", "おはようございます。今日はいい天気ですね。散歩しましょうか。"] },
    length: { value: 10, options: [5, 10, 15, 20, 0] },
    kinds: { value: ["mean", "repeat", "say", "reply"], options: [{ id: "mean", name: "What it means" }, { id: "repeat", name: "Repeat after me" }, { id: "say", name: "Say it in Japanese" }, { id: "reply", name: "Answer in Japanese" }] },
    coach: false,
    mix: true,
  };
  readonly items = [
    { kind: "mean", line: "天気", reading: "てんき", meaning: "weather", ask: "A red one. 天気. Do you know what that means?", accept: ["weather"], colour: "red", after: "yellow", word: "天気", pitch: [phrase("て1 ん0 き0")] },
    { kind: "say", line: "水をください", reading: "みずをください", meaning: "water, please", ask: "A yellow one. How do you say water, please?", accept: ["水をください", "みずをください"], colour: "yellow", after: "yellow", word: "水", pitch: [phrase("み0 ず1 を1 く1 だ1 さ1 い0")] },
    { kind: "mean", line: "昨日本を買いました", reading: "きのうほんをかいました", meaning: "I bought a book yesterday", ask: "This one's green. What does 昨日本を買いました mean?", accept: ["I bought a book yesterday"], colour: "green", after: "green", word: "買う", pitch: [phrase("き0 の1 う0"), phrase("ほ1 ん0 を0"), phrase("か0 い1 ま1 し0 た0")] },
    { kind: "mean", line: "犬", reading: "いぬ", meaning: "dog", ask: "A new one. Do you know what 犬 means in English?", accept: ["dog"], colour: "new", after: "red", word: "犬", pitch: [phrase("い0 ぬ1", true)] },
    { kind: "repeat", line: "駅はどこですか", reading: "えきはどこですか", meaning: "where is the station", ask: "A red one. Say 駅はどこですか.", accept: ["駅はどこですか"], colour: "red", after: "red", word: "駅", pitch: null },
    { kind: "answer", line: "お元気ですか", reading: "おげんきですか", meaning: "how are you", ask: "お元気ですか", accept: ["元気です"], colour: "", after: "", word: "", pitch: null },
    { kind: "repeat", line: "友達", reading: "ともだち", meaning: "friend", ask: "Your voice fell after も, but ともだち stays up to the end. Keep the last three kana on one level. Here it is once. 友達。 Now you.", accept: ["友達"], colour: "green", after: "green", word: "友達", pitch: [phrase("と0 も1 だ1 ち1")],
      tone: { line: "友達", reading: "ともだち", meaning: "friend", colour: "green", kind: "fall", result: "", model: "m1", take: "t1", phrases: FELL, before: null } },
    { kind: "mean", line: "本", reading: "ほん", meaning: "book", ask: "ともだち stays up now. A green one. 本. What is it?", accept: ["book"], colour: "green", after: "green", word: "本", pitch: [phrase("ほ1 ん0")],
      tone: { line: "友達", reading: "ともだち", meaning: "friend", colour: "green", kind: "", result: "better", model: "m1", take: "t2", phrases: FLAT, before: FELL } },
    { kind: "repeat", line: "京都は明日雨が降ります", reading: "きょうとはあしたあめがふります", meaning: "it will rain in Kyoto tomorrow", ask: "Your voice stayed low in あした. Let it rise on し. Now you.", accept: ["京都は明日雨が降ります"], colour: "yellow", after: "yellow", word: "", pitch: null,
      tone: { line: "京都は明日雨が降ります", reading: "きょうとはあしたあめがふります", meaning: "it will rain in Kyoto tomorrow", colour: "yellow", kind: "early", result: "", model: "m3", take: "t3", phrases: WHOLE, before: null } },
  ];

  words() {
    const word = (line: string, reading: string, meaning: string, days: number, ruby: [string, string][] = []) => ({ word: line, reading, ruby, meaning, days });
    return {
      green_days: 3,
      said: { 友達: { right: 1, off: 2, last: "off", problem: "fall", at: 30, streak: 2 }, 先生: { right: 0, off: 1, last: "off", problem: "early", at: 20, streak: 1 }, 天気: { right: 3, off: 1, last: "right", problem: "late", at: 40, streak: 3 } },
      words: {
        green: [word("ありがとう", "ありがとう", "thank you", 4), word("水", "みず", "water", 3, [["水", "みず"]]), word("もちろん", "もちろん", "of course", 3)],
        yellow: [word("天気", "てんき", "weather", 2, [["天気", "てんき"]]),
          word("お疲れ様", "おつかれさま", "good work", 1, [["疲", "つか"], ["様", "さま"]]),
          word("友達", "ともだち", "friend", 2, [["友達", "ともだち"]]),
          word("行きましょう", "いきましょう", "let's go, shall we go", 1, [["行", "い"]]),
          word("ちょっと待って", "ちょっとまって", "wait a moment", 1, [["待", "ま"]]),
          word("行きます", "いきます", "I go, I will go", 1, [["行", "い"]]),
          word("安い", "やすい", "cheap", 2, [["安", "やす"]]),
          word("ちょっと待ってください、今行きます", "ちょっとまってください、いまいきます", "please wait a moment, I am coming now", 1, [["待", "ま"], ["今", "いま"], ["行", "い"]]),
        ],
        red: [word("駅", "えき", "train station", 0, [["駅", "えき"]]), word("すぐに", "すぐに", "right away", 0), word("いらっしゃいませ", "いらっしゃいませ", "welcome, said by the staff when you walk into a shop", 1), ...this.more("red", 14)],
        new: this.more("new", 120),
      },
    };
  }

  private more(colour: string, n: number) {
    const some: { word: string; reading: string; ruby: [string, string][]; meaning: string }[] = [
      { word: "犬", reading: "いぬ", ruby: [["犬", "いぬ"]], meaning: "dog" },
      { word: "雨", reading: "あめ", ruby: [["雨", "あめ"]], meaning: "rain" },
      { word: "大きい", reading: "おおきい", ruby: [["大", "おお"]], meaning: "big" },
      { word: "こんばんは", reading: "こんばんは", ruby: [], meaning: "good evening" },
    ];
    return Array.from({ length: n }, (_, i) => ({ ...some[i % 4], days: colour === "red" ? i % 2 : 0 }));
  }

  get item() {
    return this.items[this.at % this.items.length];
  }

  private say(role: string, text: string, verdict = "") {
    this.lines.push({ id: this.lines.length + 1, ts: Date.now() / 1000, role, text, verdict });
  }

  /** A practice as the real hub answered it (test/samples), shown in place of the questions here, and what a tapped word is taught with. */
  sample: Record<string, any> | null = null;
  taught: { examples: unknown[]; audio: string; slow: string } | null = null;
  show(name: string | null) {
    this.sample = name ? JSON.parse(readFileSync(`${import.meta.dir}/samples/coach-${name}.json`, "utf8")) : null;
    this.taught = name ? JSON.parse(readFileSync(`${import.meta.dir}/samples/examples${name === "new-asked" ? "-while-asked" : ""}.json`, "utf8")) : null;
  }

  /** What a tapped word is taught with: that of the word he just answered, else the kept one. */
  teach(surface: string) {
    const card = this.sample?.session.was?.card;
    const from = card?.word === surface ? card : this.taught;
    return from ? { examples: from.examples, audio: from.audio, slow: from.slow } : {};
  }

  /** The practice the way GET /v1/coach shows it. */
  view(): Record<string, any> {
    if (this.sample) return this.sample;
    const it = this.item;
    const hidden = it.kind === "say";
    const item = { id: `q${this.at}`, kind: it.kind, question: it.ask, line: hidden ? "" : it.line, reading: hidden ? "" : it.reading, meaning: hidden ? it.meaning : "", colour: it.colour, word: hidden || it.word === it.line ? "" : it.word, pitch: hidden ? null : it.pitch, tone: ("tone" in it && it.tone) || null };
    const language = this.language ? { language: this.language } : {};
    return this.on
      ? { on: true, last: null, ...language, session: { id: 1, persona: "diablo", status: this.paused ? "paused" : "asking", right: this.right, missed: this.missed, size: this.size, results: this.results, item, was: this.was, lines: this.lines } }
      : { on: false, last: this.last, ...language, session: null };
  }

  /** Opens question at as if the ones before it were answered: right, with help, right, missed, and so on. */
  jump(at: number) {
    const pattern = ["right", "help", "right", "missed"];
    Object.assign(this, { on: at >= 0, paused: false, at: Math.max(0, at), lines: [] });
    this.results = Array.from({ length: Math.max(0, at) }, (_, i) => pattern[i % pattern.length]);
    this.right = this.results.filter((r) => r !== "missed").length;
    this.missed = this.results.length - this.right;
    const was = at > 0 ? this.items[(at - 1) % this.items.length] : null;
    this.was = was ? { line: was.line, meaning: was.meaning, right: true, colour: was.after, before: was.colour || "new", pitch: was.kind === "say" ? was.pitch : null } : null;
    if (at < 0) {
      Object.assign(this, { right: 7, missed: 3 });
      this.end();
    }
  }

  private end() {
    this.last = { right: this.right, missed: this.missed, at: Date.now() / 1000 - 600, seconds: 7 * 60 + 30, moved: this.moved.length ? this.moved : [
      { word: "天気", reading: "てんき", meaning: "weather", from: "red", to: "yellow" },
      { word: "友達", reading: "ともだち", meaning: "friend", from: "yellow", to: "green" },
      { word: "犬", reading: "いぬ", meaning: "dog", from: "new", to: "red" },
    ] };
    this.on = false;
  }

  /** The practice settings the way GET /v1/coach/settings shows them, after any change PUT made. */
  setSettings(change: Record<string, unknown>) {
    const s = this.settings;
    if (typeof change.language === "string") s.language.value = change.language;
    if (typeof change.level === "number") s.level.value = change.level;
    if (typeof change.length === "number") s.length.value = change.length;
    if (Array.isArray(change.kinds)) s.kinds.value = change.kinds.filter((k): k is string => typeof k === "string");
    if (typeof change.coach === "boolean") s.coach = change.coach;
    if (typeof change.mix === "boolean") s.mix = change.mix;
    return s;
  }

  /** A word's practice standing for the word popup, null when it is not one of his. */
  standing(surface: string) {
    const by = this.words().words as Record<string, { word: string; days: number }[]>;
    for (const colour of ["green", "yellow", "red", "new"]) {
      const hit = by[colour].find((w) => w.word === surface);
      if (hit) return { colour, days: hit.days, need: 3 };
    }
    return this.added.some((w) => w.word === surface) ? { colour: "new", days: 0, need: 3 } : null;
  }

  take(what: string, text: string) {
    if (what === "start") {
      if (this.paused) this.paused = false;
      else Object.assign(this, { on: true, right: 0, missed: 0, was: null, lines: [], results: [], moved: [], started: Date.now() / 1000 });
      this.say("assistant", `With pleasure. ${this.item.ask}`);
    } else if (what === "stop") {
      if (this.on) this.last = { right: this.right, missed: this.missed, at: Date.now() / 1000, seconds: Math.round(Date.now() / 1000 - this.started), moved: this.moved };
      this.on = false;
    } else if (/tokyo/i.test(text)) {
      return { reply: "", coach: null, other: true };
    } else if (/hint/i.test(text)) {
      this.say("user", text, "hint");
      this.hinted = true;
      this.say("assistant", "You look up to see it.");
    } else {
      const good = this.item.accept.some((a) => a === text.toLowerCase().trim());
      this.say("user", text, good ? "right" : "give_up");
      const was = this.item;
      const colour = good ? was.after : was.colour && "red";
      this.was = { line: was.line, meaning: was.meaning, right: good, colour, before: was.colour, pitch: was.kind === "say" ? was.pitch : null };
      if (was.colour && colour && was.colour !== colour) this.moved.push({ word: was.word || was.line, reading: was.reading, meaning: was.meaning, from: was.colour, to: colour });
      this.results.push(good ? (this.hinted ? "help" : "right") : "missed");
      this.hinted = false;
      this.at += 1;
      if (good) this.right += 1;
      else this.missed += 1;
      this.say("assistant", good ? `Just so. ${this.item.ask}` : `${was.line} means ${was.meaning}. ${this.item.ask}`);
    }
    return { reply: this.lines[this.lines.length - 1]?.role === "assistant" ? this.lines[this.lines.length - 1].text : "", coach: {} };
  }
}

const PARTICLES = new Set(["は", "が", "を", "に", "で", "の", "も", "と", "か", "へ"]);
const LOOKED: Record<string, { reading: string; meaning: string | null; pitch: unknown }> = {
  天気: { reading: "てんき", meaning: "weather", pitch: [{ moras: [["て", 1], ["ん", 0], ["き", 0]], drop: false }] },
  買いました: { reading: "かいました", meaning: "bought", pitch: null },
  水: { reading: "みず", meaning: "water", pitch: [{ moras: [["み", 0], ["ず", 1]], drop: false }] },
  本: { reading: "ほん", meaning: null, pitch: [{ moras: [["ほ", 1], ["ん", 0]], drop: false }] },
};

/** The words of a text as the hub cuts them, for the fake: the browser's own segmenter, particles apart. */
export function fakeWords(text: string) {
  const out: { at: number; end: number; surface: string; lemma: string; reading: string; kind: string }[] = [];
  for (const part of new Intl.Segmenter("ja", { granularity: "word" }).segment(text)) {
    if (!/[぀-ヿ㐀-鿿]/.test(part.segment)) continue;
    const kind = !part.isWordLike ? "mark" : PARTICLES.has(part.segment) ? "particle" : "word";
    out.push({ at: part.index, end: part.index + part.segment.length, surface: part.segment, lemma: part.segment, reading: LOOKED[part.segment]?.reading ?? "", kind });
  }
  return out;
}

export function fakeWord(surface: string, reading: string, lemma: string) {
  const known = LOOKED[surface] ?? LOOKED[lemma];
  return { surface, reading: known?.reading ?? reading, lemma, meaning: known?.meaning ?? null, pitch: known?.pitch ?? null };
}

const pieces = (text: string, size: number) => text.match(new RegExp(`[\\s\\S]{1,${size}}`, "g")) ?? [];

export class FakeTurn {
  n = 0;
  text = "";
  state: "thinking" | "doing" = "thinking";
  steps: { step: string; tool: string }[] = [];
  notes: { after: number; text: string }[] = [];
  since = Date.now() / 1000;

  constructor(private hub: FakeHub, readonly id: string, readonly section: string, readonly clientId: string | undefined, readonly message: number | null, readonly persona: string) {}

  tell(more: Record<string, unknown>) {
    this.hub.push({ kind: "turn", section: this.section, turn: this.id, ...(this.clientId ? { client_id: this.clientId } : {}), persona: this.persona, n: ++this.n, ...more });
  }

  step(step: string, tool: string) {
    this.state = "doing";
    this.steps.push({ step, tool });
    this.tell({ state: "doing", step, tool });
  }

  write(add: string, at = this.text.length) {
    this.text = this.text.slice(0, at) + add;
    this.hub.push({ kind: "turn_text", section: this.section, turn: this.id, n: ++this.n, at, add });
  }

  aside(note: string) {
    this.text = "";
    this.notes.push({ after: this.steps.length, text: note });
    this.hub.push({ kind: "turn_text", section: this.section, turn: this.id, n: ++this.n, at: 0, add: "", note, after: this.steps.length });
  }

  end(state: "done" | "failed", id?: number) {
    this.hub.liveTurns = this.hub.liveTurns.filter((t) => t !== this);
    this.tell({ state, ...(id ? { id } : {}) });
  }

  snapshot() {
    return { turn: this.id, section: this.section, source: "phone", client_id: this.clientId, message: this.message, persona: this.persona, since: this.since, state: this.state, n: this.n, steps: this.steps, notes: this.notes, text: this.text };
  }
}

export class FakeHub {
  server: Server<undefined>;
  role: "primary" | "standby" = "primary";
  /** A standby that mirrors: health answers 503, and only its status says which hub it mirrors. */
  mirroring = false;
  primary: string | null = null;
  /** The hubs pairing and whoami name; null is a hub from before it named them. */
  hubs: string[] | null = null;
  whoamiAsked = 0;
  whoamiMs = 0;
  /** Answers 502 to everything, and closes streams, while true. */
  down = false;
  /** The next chat calls answer with these statuses, one each, instead of running. */
  chatFails: number[] = [];
  tokens = new Set<string>(["tok-known"]);
  sections: Section[] = [section("diablo", "Diablo", 0), section("workout", "Workout", 1), section("japanese", "Japanese", 2)];
  messages: (Message & { section: string })[] = [];
  questions: Question[] = [];
  /** Standing approvals, newest first, revoked ones too. */
  rules: ApprovalRule[] = [];
  tasks: Task[] = [];
  talks: Talk[] = [];
  saidInTalks: { id: string; text: string }[] = [];
  private saidIds = new Set<string>();
  /** Held back by a test: each line of his waits for it before the hub answers. */
  holdSay: Promise<void> | null = null;
  talksRead = 0;
  busy: BusyTurn[] = [];
  /** What GET /v1/load answers; invented numbers for a Pi. */
  load: LoadSnapshot = loadSnapshot("calm");
  /** How many times the load was asked. */
  loadAsked = 0;
  /** The client id of every chat call, the refused ones too, in order. */
  attempts: string[] = [];
  /** Every line chat received, in order, with its client id. */
  received: { text: string; clientId: string; attachments?: string[]; aloud?: boolean }[] = [];
  /** Whether each answer to a question asked for its reply to be read aloud. */
  answersAloud: boolean[] = [];
  /** What the next replies say instead of the line heard, one each. */
  replies: string[] = [];
  /** What was uploaded, by id, with the bytes as they arrived. */
  files = new Map<string, Attached & { bytes: ArrayBuffer }>();
  /** The next uploads answer with these statuses, one each, instead of being stored. */
  uploadFails: number[] = [];
  revoked: number[] = [];
  /** Sections whose messages answer 404, like one deleted between two calls. */
  broken = new Set<string>();
  /** The food log by day, and targets only when a test sets them. */
  meals: FakeMeal[] = fakeMeals(daysAgo(0));
  /** Every request to look at meal photos, and the rules the meals room reads. */
  mealPhotos: Record<string, unknown>[] = [];
  photoRules = { on: true, most: 6 };
  photoMs = 0;
  mealTargets: FakeTargets = {};
  /** Product scanning: whether the switch is on, what the products are, and what the next label photo says. Invented, like the codes. */
  products = { on: true, away: false, asks: true, delayMs: 0, list: fakeProducts() as FakeProduct[], logged: [] as { id: number; amount: number; unit: string; client_id: string }[], saved: [] as Record<string, unknown>[] };
  body: FakeBody = { waist: [], weight: [], goal: null };
  /** The workout room's sessions, newest last: invented sets and reps. */
  workout: FakeSession[] = [
    { id: "s-1", exercise: "squats", sets: [15, 15, 12], at: "10:40", open: false, effort: "normal" },
    { id: "s-2", exercise: "inverted rows", sets: [8, 8, 7], at: "13:05", open: false, effort: "hard" },
  ];
  /** Earlier days' sessions, newest first, for each exercise's history. */
  workoutPast: FakeSession[] = [
    { id: "p-1", exercise: "push-ups", sets: [14, 12, 12], at: "18:10", open: false, effort: "easy", day: daysAgo(1) },
    { id: "p-2", exercise: "pull-ups", sets: [6, 6, 5], at: "17:30", open: false, effort: "hard", day: daysAgo(1), weight: 5, kind: "added" },
    { id: "p-3", exercise: "plank", sets: [45, 40], at: "12:00", open: false, effort: "normal", day: daysAgo(2) },
    { id: "p-4", exercise: "squats", sets: [15, 15, 15], at: "09:40", open: false, effort: "normal", day: daysAgo(3) },
    { id: "p-5", exercise: "inverted rows", sets: [8, 8, 8], at: "11:20", open: false, effort: "normal", day: daysAgo(3) },
  ];
  /** Sets a day for two weeks by group, oldest first: invented. */
  workoutDays: Record<string, number[]> = {
    push: [3, 0, 4, 2, 0, 5, 3, 0, 4, 3, 2, 0, 3, 0],
    pull: [2, 3, 0, 2, 0, 3, 2, 0, 3, 0, 3, 0, 3, 3],
    legs: [0, 4, 2, 0, 0, 3, 0, 0, 4, 0, 3, 3, 0, 3],
    core: [2, 0, 2, 0, 0, 2, 2, 0, 0, 2, 0, 2, 0, 0],
  };
  /** The words each chat line carried for where he was in the app. */
  places: string[][] = [];
  agents: (string | null)[] = [];
  workoutRecent = ["push-ups", "squats", "inverted rows", "plank"];
  /** The groceries room's rows: invented items. */
  groceries: { id: number; name: string; state: "need" | "got" | "home" | "used" | "tossed" | "dropped" }[] = [
    { id: 1, name: "Oat milk", state: "need" },
    { id: 2, name: "Rye bread", state: "need" },
    { id: 3, name: "Apples", state: "got" },
    { id: 4, name: "Lentils", state: "home" },
  ];
  groceriesOften = [{ name: "Carrots", times: 5 }, { name: "Yoghurt", times: 3 }];
  /** The taste room's entries: invented people and tastes. */
  tastes: { id: number; person: string; category: string; item: string; context: string; stance: string; note: string; certainty: string; aspiration: string }[] = [
    { id: 1, person: "Marcus", category: "food", item: "Mushrooms", context: "", stance: "dislike", note: "", certainty: "high", aspiration: "" },
    { id: 2, person: "Marcus", category: "food", item: "Potato", context: "on pizza", stance: "dislike", note: "", certainty: "high", aspiration: "" },
    { id: 3, person: "Marcus", category: "food", item: "Potatoes", context: "", stance: "like", note: "", certainty: "high", aspiration: "" },
    { id: 4, person: "Marcus", category: "food", item: "Olives", context: "", stance: "dislike", note: "", certainty: "high", aspiration: "toward" },
    { id: 5, person: "Marcus", category: "clothing", item: "Wide jeans", context: "", stance: "love", note: "Dark wash", certainty: "high", aspiration: "" },
    { id: 6, person: "Marcus", category: "music", item: "Jazz", context: "", stance: "like", note: "", certainty: "medium", aspiration: "" },
    { id: 7, person: "Alex", category: "food", item: "Sushi", context: "", stance: "love", note: "", certainty: "low", aspiration: "" },
    { id: 8, person: "Alex", category: "food", item: "Peanuts", context: "", stance: "avoid", note: "Allergic", certainty: "low", aspiration: "" },
  ];
  /** The calendar room's block: an invented degree, the real plan and one what-if. */
  calendar: Block = calendarBlock();
  /** The reminders the den counts down to: invented. */
  reminders: Reminder[] = [];
  usage: UsageMode = "full";
  usageFixes: UsageFixes = { left: null, since: null, allowed: false };
  /** The next flight, as GET /v1/flights/next answers; null when there is none. */
  trip: Trip | null = null;
  /** What he remembers: invented facts. */
  facts: MemoryFact[] = [];
  settings = new Map<string, string>();
  reads: Record<string, number> = {};
  readsMissing = false;
  coach = new FakeCoach();
  /** Each practice recording asked for, "model m1" or "take t1 2" with its mora. */
  clipsAsked: string[] = [];
  /** What each practice call said of who heard the line. */
  answeredBy: unknown[] = [];
  wordsAsked: string[][] = [];
  wordAsked: string[] = [];
  sttHeard: { bytes: number; caller: string }[] = [];
  sttSays = "weather";
  spoken: string[] = [];
  readings: Record<string, string> = { 今日: "きょう", 天気: "てんき", 大丈夫: "だいじょうぶ", 行: "い", 食: "た", 疲: "つか", 様: "さま", 日本語: "にほんご", 勉強: "べんきょう", 先生: "せんせい", 明日: "あした", 雨: "あめ" };
  readerMissing = false;
  furiganaMissing = false;
  furiganaAsked: string[][] = [];

  ruby(text: string): [string, string][] {
    const words = Object.keys(this.readings).sort((a, b) => b.length - a.length);
    const out: [string, string][] = [];
    for (let i = 0; i < text.length; ) {
      const w = words.find((x) => text.startsWith(x, i));
      if (w) {
        out.push([w, this.readings[w]]);
        i += w.length;
      } else i++;
    }
    return out;
  }
  private nextId = 1;
  private nextDevice = 1;
  private streams = new Set<ReadableStreamDefaultController<Uint8Array>>();
  private seen = new Map<string, { id: number; user_id: number; reply: string }>();

  /** Claude's sign-in, as GET /v1/claude/auth answers. */
  claude: ClaudeAuth = { needed: false, since: null, token: true, signing_in: false, url: "" };
  /** How long starting a sign-in and checking its code take, like the real hub's claude runs. */
  claudeLoginMs = 0;
  claudeCodeMs = 0;
  /** The next sign-in start answers 502 with this, once. */
  claudeLoginFails: string | null = null;
  /** A hub from before Claude's sign-in: its routes answer 404. */
  claudeMissing = false;
  /** The code the fake sign-in page shows; any other answers 400. */
  claudeCodeGood = "fake-code-1234";

  /** Claude's login runs out or comes back, told to the stream the way the hub tells it. */
  setClaudeNeeded(needed: boolean) {
    this.claude = { ...this.claude, needed, since: needed ? Date.now() / 1000 : null };
    this.push({ kind: "claude_auth", needed });
  }

  /** How long a chat turn takes; while it runs the hub reports it as busy, like the real one. */
  chatDelayMs = 0;

  /** Chat turns whose agent fails: the line was stored, then taken away again. */
  chatBreaks = 0;

  /** Chat requests that never answer, like one sent just before the hub restarted. */
  chatHangs = 0;

  writeMs = 0;
  writeSize = 12;
  noteFirst: string | null = null;
  liveTurns: FakeTurn[] = [];
  turnsAsked = 0;
  private nextTurn = 1;
  private wordStreams = new Set<ReadableStreamDefaultController<Uint8Array>>();

  begin(sectionId: string, clientId?: string, message: number | null = null, persona = "diablo"): FakeTurn {
    const turn = new FakeTurn(this, `turn-${this.nextTurn++}`, sectionId, clientId, message, persona);
    this.liveTurns.push(turn);
    turn.tell({ state: "thinking" });
    return turn;
  }

  /** Client ids of the turns running now: the same line again is refused as still running. */
  running = new Set<string>();

  /** Says it is restarting, drops every stream and answers nothing for `ms`, like the real hub's restart. */
  restart(ms: number) {
    this.push({ kind: "restarting", reason: "merged on main", at: Date.now() / 1000, back_s: Math.round(ms / 1000) });
    this.down = true;
    this.closeStreams();
    setTimeout(() => {
      this.down = false;
    }, ms);
  }

  constructor(port = 0) {
    this.server = Bun.serve({ port, idleTimeout: 0, fetch: (req) => this.handle(req) });
  }

  get base() {
    return `http://127.0.0.1:${this.server.port}`;
  }

  stop() {
    this.closeStreams();
    this.server.stop(true);
  }

  resolveMs = 1200;

  /** The room camera: on streams a made up picture with one person in it, off answers 503 off like the hub. */
  cameraOn = true;
  cameraPowerCalls: boolean[] = [];

  private cameraStatus() {
    return this.cameraOn ? { state: "live", on: true, host: "camerabox", view: "320x180" } : { state: "off", on: false, host: "camerabox", view: "320x180" };
  }

  private cameraStream(): Response {
    if (!this.cameraOn) return this.json(this.cameraStatus(), 503);
    const jpeg = Uint8Array.from(atob(FAKE_FRAME), (c) => c.charCodeAt(0));
    const vision = JSON.stringify({ seq: 1, t: 0, size: [320, 180], people: [{ id: 1, box: [0.45, 0.36, 0.58, 0.84], score: 0.9, keypoints: FAKE_POSE, gestures: [] }], objects: [], gestures: [] });
    let n = 0;
    let timer: ReturnType<typeof setInterval>;
    const enc = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start: (c) => {
        const send = () => {
          if (!this.cameraOn) {
            clearInterval(timer);
            c.close();
            return;
          }
          n++;
          c.enqueue(enc.encode(`--diablo-frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${jpeg.length}\r\nX-Camera-Frame: ${n}\r\nX-Vision: ${vision}\r\n\r\n`));
          c.enqueue(jpeg);
          c.enqueue(enc.encode("\r\n"));
        };
        send();
        timer = setInterval(send, 200);
      },
      cancel: () => clearInterval(timer),
    });
    return new Response(stream, { headers: { "Content-Type": "multipart/x-mixed-replace; boundary=diablo-frame" } });
  }

  workoutPanel(): Block[] {
    return [workoutLogger(this.workout, this.workoutRecent, this.workoutPast), workoutBars(this.workoutDays, this.workout)];
  }

  /** Stores a message as the hub would, and tells the stream. */
  say(text: string, sectionId = "diablo", role = "assistant", meta: Record<string, unknown> = {}): Message {
    const m = { id: this.nextId++, role, text, ts: Date.now() / 1000, meta: { section: sectionId, ...meta }, section: sectionId };
    this.messages.push(m);
    return m;
  }

  read(sectionId: string, id: number): number {
    if (id > (this.reads[sectionId] ?? 0)) {
      this.reads[sectionId] = id;
      this.push({ kind: "read", section: sectionId, id });
    }
    return this.reads[sectionId];
  }

  needsMissing = false;
  news = new Set<string>();
  dismissed: string[] = [];
  dismissFails: string | null = null;

  needs(): Need[] {
    const open = this.questions.filter((q) => q.state === "pending" && !this.news.has(q.id) && !String(q.conv ?? "").startsWith("web-"));
    return [
      ...open.map((q) => ({ id: q.id, kind: "question" as const, title: q.header, text: q.question, since: q.created ?? 0, question: q })),
      ...this.tasks.filter((t) => t.state === "waiting").map((t) => ({ id: t.id, kind: "task" as const, title: t.title, text: t.ask?.question ?? t.step, since: t.updated_at ?? 0 })),
    ];
  }

  push(event: Record<string, unknown>) {
    const send = (out: Record<string, unknown>) => {
      const data = new TextEncoder().encode(`data: ${JSON.stringify(out)}\n\n`);
      for (const c of out.kind === "turn_text" ? this.wordStreams : this.streams) c.enqueue(data);
    };
    send(event);
    if (!this.needsMissing && (event.kind === "question" || event.kind === "task")) send({ kind: "needs", needs: this.needs() });
  }

  closeStreams() {
    for (const c of this.streams) {
      try {
        c.close();
      } catch {
        // already closed
      }
    }
    this.streams.clear();
    this.wordStreams.clear();
  }

  get streaming() {
    return this.streams.size;
  }

  private async productsCall(path: string, body: Record<string, unknown>): Promise<Response> {
    const P = this.products;
    if (!P.on) return this.json({ detail: "Not Found" }, 404);
    if (P.delayMs) await Bun.sleep(P.delayMs);
    if (path === "/v1/products/scan") {
      const code = String(body.text).match(/(?:^|\/01\/0?)([0-9]{13})(?:\?.*)?$/)?.[1];
      if (!code) return this.json({ state: /[a-z]/i.test(String(body.text)) ? "no_code" : "wrong_code" });
      const product = P.list.find((p) => p.code === code);
      if (!product) return this.json({ code, own: code.startsWith("2"), state: P.away ? "offline" : "missing" });
      const again = P.logged.some((x) => x.id === product.id);
      return this.json({ code, own: false, state: product.missing.length ? "incomplete" : "found", product, logged_at: again ? Date.now() / 1000 - 60 : null });
    }
    if (path === "/v1/products/label") {
      const code = body.code ? String(body.code) : null;
      const product = code ? P.list.find((p) => p.code === code) : undefined;
      return this.json({
        state: "label", belongs: code ? "scan" : P.asks ? "ask" : "name", product: product?.id ?? null,
        choices: code || !P.asks ? [] : P.list.map(({ id, name, brand }) => ({ id, name, brand })),
        draft: { name: product?.name ?? (P.asks || code ? "" : "Rye crackers"), brand: product?.brand ?? "", basis: "g", serving: { amount: 25, unit: "g" }, pack: null, values: { kcal: 402, protein_g: 11, carbs_g: 62.5, sugar_g: 1.8, fat_g: 9.4, saturated_fat_g: 1.1, salt_g: 1.2 }, doubts: ["sugar_g"], code, photo: String(body.file) },
      });
    }
    const id = Number(path.match(/^\/v1\/products\/(\d+)\/log$/)?.[1]);
    if (id) {
      const p = P.list.find((x) => x.id === id);
      if (!p) return this.json({ detail: "no such product" }, 400);
      const sum = eaten(readProduct(p)!, String(body.amount), body.unit as Unit);
      if (!sum) return this.json({ detail: "that is no amount" }, 400);
      const key = String(body.client_id);
      if (!P.logged.some((x) => x.client_id === key)) {
        P.logged.push({ id, amount: Number(body.amount), unit: String(body.unit), client_id: key });
        this.meals.push({ id: Date.now(), day: daysAgo(0), hour: 15, minute: 20, what: p.name, kind: "snack", kcal: sum.kcal, nutrients: sum.n as Record<string, number> });
      }
      this.push({ kind: "panel", modules: ["meals", "today"] });
      return this.json({ meal: { id: this.meals.at(-1)!.id } });
    }
    P.saved.push(body);
    const values = body.values as Record<string, number>;
    if (!body.name || !Object.keys(values).length) return this.json({ detail: "the product needs a name" }, 400);
    const old = P.list.find((p) => p.id === body.id || (!!body.code && p.code === body.code));
    const basis = String(body.basis);
    const product: FakeProduct = {
      id: old?.id ?? P.list.length + 1, code: (body.code as string) ?? old?.code ?? null, name: String(body.name), brand: String(body.brand ?? ""), basis, serving: body.serving as FakeProduct["serving"], pack: body.pack as FakeProduct["pack"],
      values, source: "label", source_title: null, link: null, units: [...(body.serving || basis === "serving" ? ["serving"] : []), ...(basis === "serving" ? [] : [basis]), ...(body.pack ? ["pack"] : [])],
      missing: ["kcal", "protein_g", "carbs_g", "fat_g"].filter((k) => !(k in values)),
    };
    P.list = [...P.list.filter((p) => p !== old), product];
    return this.json({ product });
  }

  private json(body: unknown, status = 200) {
    return Response.json(body, { status });
  }

  private async handle(req: Request): Promise<Response> {
    const url = new URL(req.url);
    const path = url.pathname;
    if (this.down) return new Response("down", { status: 502 });
    if (path === "/v1/standby/status") return this.json({ role: this.role, state: this.mirroring ? "mirror" : "active", ...(this.primary ? { primary: this.primary } : {}) });
    if (this.mirroring) return this.json({ detail: "standby hub, mirror" }, 503);
    if (path === "/v1/health") return this.json({ ok: true, role: this.role });
    if (path === "/v1/pair" && req.method === "POST") {
      const body = (await req.json()) as { code: string; name: string };
      if (body.code !== CODE) return this.json({ detail: "that code is wrong, used or expired" }, 403);
      const token = `tok-${this.nextDevice}`;
      this.tokens.add(token);
      return this.json({ token, device: { id: this.nextDevice++, name: body.name }, hub: "fake", ...(this.hubs ? { hubs: this.hubs } : {}) });
    }
    const token = req.headers.get("X-Diablo-Token") ?? url.searchParams.get("token");
    if (!token || !this.tokens.has(token)) return this.json({ detail: "forbidden" }, 403);

    if (path === "/v1/events") {
      let held: ReadableStreamDefaultController<Uint8Array>;
      const stream = new ReadableStream<Uint8Array>({
        start: (c) => {
          held = c;
          this.streams.add(c);
          if (url.searchParams.get("text") === "1") this.wordStreams.add(c);
          c.enqueue(new TextEncoder().encode("retry: 3000\n\n"));
        },
        cancel: () => void (this.streams.delete(held), this.wordStreams.delete(held)),
      });
      return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
    }
    if (path === "/v1/whoami") {
      this.whoamiAsked += 1;
      if (this.whoamiMs) await Bun.sleep(this.whoamiMs);
      return this.json({ master: false, device: { id: 1, name: "Test phone" }, hub: "fake", ...(this.hubs ? { hubs: this.hubs } : {}) });
    }
    if (path === "/v1/sections") return this.json({ sections: this.sections });
    if (path === "/v1/read") {
      if (this.readsMissing) return this.json({ detail: "Not Found" }, 404);
      if (req.method !== "POST") return this.json({ read: this.reads });
      const body = (await req.json()) as { section: string; id: number };
      return this.json({ section: body.section, id: this.read(body.section, body.id) });
    }
    const msgs = path.match(/^\/v1\/sections\/([^/]+)\/messages$/);
    if (msgs) {
      const id = decodeURIComponent(msgs[1]);
      if (this.broken.has(id)) return this.json({ detail: "no such section" }, 404);
      const after = Number(url.searchParams.get("after") ?? 0);
      const before = Number(url.searchParams.get("before") ?? 0);
      const limit = Number(url.searchParams.get("limit") ?? 100);
      let list = this.messages.filter((m) => m.section === id && m.id > after && (before <= 0 || m.id < before));
      list = after > 0 ? list.slice(0, limit) : list.slice(-limit);
      return this.json({ messages: list.map(({ section: _s, ...m }) => m) });
    }
    if (path === "/v1/files" && req.method === "POST") {
      const bytes = await req.arrayBuffer();
      const fail = this.uploadFails.shift();
      if (fail) return this.json({ detail: `failed with ${fail}` }, fail);
      if (!bytes.byteLength) return this.json({ detail: "empty" }, 400);
      if (bytes.byteLength > 20 * 1024 * 1024) return this.json({ detail: "too big" }, 413);
      const kept = { id: `file-${this.files.size + 1}`, name: (url.searchParams.get("name") ?? "file").split("/").pop()!, size: bytes.byteLength, media_type: req.headers.get("Content-Type") ?? "application/octet-stream" };
      this.files.set(kept.id, { ...kept, bytes });
      return this.json(kept);
    }
    const stored = path.match(/^\/v1\/files\/([^/]+)$/);
    if (stored) {
      const f = this.files.get(stored[1]);
      return f ? new Response(f.bytes, { headers: { "Content-Type": f.media_type } }) : this.json({ detail: "no such file" }, 404);
    }
    if (path === "/v1/chat" && req.method === "POST") {
      const body = (await req.json()) as { text: string; section: string; client_id: string; attachments?: string[]; persona?: string; agent?: string; where?: string[]; reply_to?: number; aloud?: boolean };
      this.attempts.push(body.client_id);
      if (this.chatHangs > 0) {
        this.chatHangs -= 1;
        return new Promise<Response>(() => undefined);
      }
      const fail = this.chatFails.shift();
      if (fail) return this.json({ detail: `failed with ${fail}` }, fail);
      const again = this.seen.get(body.client_id);
      if (again) return this.json({ ...again, section: body.section, objects: [] });
      if (this.running.has(body.client_id)) return this.json({ detail: "still answering this message" }, 409);
      const files = (body.attachments ?? []).map((id) => this.files.get(id));
      if (files.some((f) => !f)) return this.json({ detail: "no such file" }, 404);
      this.running.add(body.client_id);
      this.received.push({ text: body.text, clientId: body.client_id, ...(files.length ? { attachments: body.attachments } : {}), ...(body.aloud ? { aloud: true } : {}) });
      this.places.push(body.where ?? []);
      this.agents.push(body.agent ?? null);
      const by = body.agent ?? body.persona ?? "diablo";
      const attachments = files.map((f) => ({ id: f!.id, name: f!.name, size: f!.size, media_type: f!.media_type }));
      const original = body.reply_to == null ? null : this.messages.find((m) => m.id === body.reply_to);
      if (body.reply_to != null && !original) return this.json({ detail: "no such message to reply to" }, 404);
      const reply_to = original
        ? { id: original.id, speaker: original.role === "user" ? "marcus" : ((original.meta?.persona as string) ?? "diablo"), ts: original.ts, source: "phone", excerpt: original.text.replace(/\s+/g, " ").slice(0, 160) }
        : null;
      const user = this.say(body.text || NO_WORDS, body.section, "user", { client_id: body.client_id, ...(body.agent ? { persona: by } : {}), origin: ORIGINS.phone, ...(files.length ? { attachments } : {}), ...(reply_to ? { reply_to } : {}) });
      this.push({ kind: "message", section: body.section, id: user.id });
      const writing = this.writeMs ? this.begin(body.section, body.client_id, user.id, by) : null;
      const ended = this.chatDelayMs ? await this.slowTurn(body.section) : (_state: "done" | "failed") => undefined;
      if (this.chatBreaks > 0) {
        this.chatBreaks -= 1;
        this.messages = this.messages.filter((m) => m !== user);
        ended("failed");
        this.running.delete(body.client_id);
        return this.json({ detail: "the agent failed" }, 502);
      }
      const said = this.replies.shift() ?? `Heard: ${body.text}`;
      if (writing) await this.writeOut(writing, said);
      const work = writing ? { client_id: body.client_id, ...(writing.steps.length ? { steps: writing.steps } : {}), ...(writing.notes.length ? { notes: writing.notes } : {}) } : {};
      const reply = this.say(said, body.section, "assistant", { ...work, ...(body.agent ? { persona: by } : {}) });
      if (writing) this.push({ kind: "message", section: body.section, id: reply.id });
      writing?.end("done", reply.id);
      const out = { id: reply.id, user_id: user.id, reply: reply.text };
      this.seen.set(body.client_id, out);
      ended("done");
      this.running.delete(body.client_id);
      return this.json({ ...out, section: body.section, objects: [], persona: by });
    }
    if (path === "/v1/needs" && !this.needsMissing) return this.json({ needs: this.needs(), now: Date.now() / 1000 });
    const dismiss = path.match(/^\/v1\/tasks\/([^/]+)\/dismiss$/);
    if (dismiss && req.method === "POST") {
      const task = this.tasks.find((t) => t.id === decodeURIComponent(dismiss[1]));
      if (this.dismissFails) return this.json({ detail: this.dismissFails }, 409);
      if (!task) return this.json({ detail: "no such task" }, 404);
      task.state = "done";
      task.ask = null;
      this.dismissed.push(task.id);
      this.push({ kind: "task", change: "done", task });
      return this.json({ task });
    }
    if (path === "/v1/questions") {
      const states = (url.searchParams.get("state") ?? "pending").split(",");
      return this.json({ questions: this.questions.filter((q) => states.includes(q.state)) });
    }
    const answer = path.match(/^\/v1\/questions\/([^/]+)\/answer$/);
    if (answer) {
      const q = this.questions.find((x) => x.id === answer[1]);
      if (!q) return this.json({ detail: "no such question" }, 404);
      if (q.state !== "pending") return this.json({ detail: "already answered" }, 409);
      const given = (await req.json().catch(() => ({}))) as { choices?: number[]; text?: string; always?: boolean; aloud?: boolean };
      this.answersAloud.push(given.aloud === true);
      if (given.always && !q.approval?.always) return this.json({ detail: "this question cannot be answered always" }, 400);
      const choices = given.always ? [q.approval?.approve ?? 0] : (given.choices ?? []);
      q.state = "answered";
      q.answer = { choices, labels: choices.map((i) => q.options[i]?.label ?? ""), text: given.text ?? "", at: Date.now() / 1000, ...(given.always ? { always: true } : {}) };
      if (given.always && q.approval) this.rules.unshift(rule(this.rules.length + 1, q.approval.kind, q.approval.target, q.approval.scope, Date.now() / 1000));
      this.push({ kind: "question", question: q, section: q.section });
      if (!given.text && !given.always && choices.length && choices.every((c) => q.quiet?.includes(c))) return this.json({ reply: "", id: 0, user_id: 0, section: q.section, objects: [], quiet: true });
      const reply = this.say("Noted.", q.section ?? "diablo");
      return this.json({ reply: reply.text, id: reply.id, user_id: 0, section: q.section, objects: [] });
    }
    if (path === "/v1/approvals/rules") return this.json({ rules: this.rules.filter((r) => r.revoked == null) });
    const revoke = path.match(/^\/v1\/approvals\/rules\/(\d+)$/);
    if (revoke && req.method === "DELETE") {
      const r = this.rules.find((x) => x.id === Number(revoke[1]));
      if (!r) return this.json({ detail: "no such rule" }, 404);
      r.revoked ??= Date.now() / 1000;
      return this.json({ rule: r });
    }
    if (path === "/v1/tasks") return this.json({ tasks: this.tasks });
    if (path === "/v1/dialogues") return this.json({ dialogues: this.talks.map(({ lines: _, now: __, ...entry }) => entry) });
    if (path.startsWith("/v1/dialogues/")) {
      const [id, what] = path.slice("/v1/dialogues/".length).split("/");
      const talk = this.talks.find((t) => t.id === id);
      if (!talk) return this.json({ detail: "There is no such talk." }, 404);
      if (!what) {
        this.talksRead += 1;
        return this.json(talk);
      }
      if (!talk.live) return this.json({ detail: "It is over." }, 409);
      if (what === "say") {
        const { text, client_id } = (await req.json()) as { text: string; client_id: string };
        if (!this.saidIds.has(client_id)) this.saidInTalks.push({ id, text });
        this.saidIds.add(client_id);
        await this.holdSay;
      } else Object.assign(talk, { live: false, state: "over", ended: (talk.began ?? talk.created) + 60, now: {} });
      this.push({ kind: "dialogue", id });
      return this.json({ ok: true });
    }
    if (path === "/v1/camera") return this.json(this.cameraStatus());
    if (path === "/v1/camera/stream") return this.cameraStream();
    if (path === "/v1/camera/power" && req.method === "POST") {
      const body = (await req.json()) as { on: boolean };
      this.cameraOn = body.on === true;
      this.cameraPowerCalls.push(this.cameraOn);
      return this.json(this.cameraStatus());
    }
    if (path === "/v1/resolve" && req.method === "POST") {
      const body = (await req.json()) as { kind: string; text: string };
      await Bun.sleep(this.resolveMs);
      return this.json(fakeResolve(String(body.text ?? ""), this.workoutRecent));
    }
    if (path === "/v1/sections/workout/panel") return this.json({ section: "workout", objects: this.workoutPanel(), generated: Date.now() / 1000 });
    if (path === "/v1/components") return this.json({ components: [{ id: "meals", title: "Meals", enabled: true, on: true }, { id: "products", title: "Product scanning", enabled: this.products.on, on: this.products.on }] });
    if (path === "/v1/settings/components.products" && req.method === "PUT") {
      this.products.on = ((await req.json()) as { value: string }).value === "on";
      return this.json({ ok: true });
    }
    if (path.startsWith("/v1/products")) return this.productsCall(path, (await req.json()) as Record<string, unknown>);
    if (path === "/v1/meals/days") {
      const q = url.searchParams;
      return this.json({ ...mealDays(this.meals, daysAgo(0), { since: q.get("since") ?? "", until: q.get("until") ?? "", detail: q.get("detail"), average: q.get("average") }, this.mealTargets, this.body), photos: this.photoRules });
    }
    if (path === "/v1/meals/photo" && req.method === "POST") {
      const body = (await req.json()) as { file?: string; files?: string[]; note?: string };
      this.mealPhotos.push(body);
      if (this.photoMs) await Bun.sleep(this.photoMs);
      if (!this.photoRules.on) return this.json({ detail: "meal photos are switched off" }, 403);
      const files = body.files?.length ? [...new Set(body.files)] : body.file ? [body.file] : [];
      if (!files.length) return this.json({ detail: "send at least one photo" }, 422);
      if (files.length > this.photoRules.most) return this.json({ detail: `at most ${this.photoRules.most} photos for one meal` }, 413);
      if (files.some((f) => !this.files.has(f))) return this.json({ detail: "no such photo; send it again" }, 422);
      const dishes = [
        { name: "Chicken curry", grams: 300, kcal: 420, protein_g: 32, carbs_g: 18, fat_g: 24 },
        { name: "Basmati rice", grams: 180, kcal: 230, protein_g: 4.5, carbs_g: 50, fat_g: 0.5 },
        { name: "Naan", grams: 90, kcal: 260, protein_g: 8, carbs_g: 45, fat_g: 5 },
        { name: "Mango lassi", grams: 250, kcal: 180, protein_g: 6, carbs_g: 32, fat_g: 3 },
      ];
      const items = dishes.slice(0, Math.min(dishes.length, files.length + 1)).map(({ name, grams, kcal, ...n }) => ({ name, grams, kcal, n, confidence: "medium" }));
      return this.json({ draft: { what: "Curry dinner", seen: "", items, kcal: items.reduce((a, x) => a + x.kcal, 0), estimated: true, photo: files[0], photos: files } });
    }
    if (path === "/v1/meals/goal") {
      const q = url.searchParams;
      const key = q.get("key") ?? "";
      const goal = fakeGoals(this.mealTargets).find((g) => g.key === key);
      if (!goal) return this.json({ detail: "no such target" }, 400);
      return this.json({ goal, ...fakeFoods(key, this.meals.filter((m) => m.day >= (q.get("since") ?? "") && m.day <= (q.get("until") ?? ""))) });
    }
    if (path === "/v1/workout/days") return this.json(workoutHistory(daysAgo(0), url.searchParams.get("since") ?? "", url.searchParams.get("until") ?? ""));
    if (path === "/v1/reminders") return this.json({ reminders: this.reminders, now: Date.now() / 1000 });
    if (path === "/v1/usage") {
      if (this.usage === "down") return this.json({ detail: "down" }, 503);
      if (this.usage === "old") return this.json({ services: [], free: [], generated: Date.now() / 1000 });
      if (this.usage === "slow") await Bun.sleep(20_000);
      return this.json(usageReport(Number(url.searchParams.get("days") ?? 14), this.usage, Date.now() / 1000, this.usageFixes));
    }
    if (path === "/v1/usage/left/cartesia" && (req.method === "PUT" || req.method === "DELETE")) {
      const value = req.method === "PUT" ? ((await req.json()) as { value: number }).value : null;
      this.usageFixes = { ...this.usageFixes, left: value, since: value === null ? null : Date.now() / 1000 };
      return this.json({ ok: true });
    }
    if (path === "/v1/usage/check/fish" && req.method === "POST") {
      this.usageFixes = { ...this.usageFixes, allowed: true };
      return this.json({ ok: true });
    }
    if (path === "/v1/flights/next") return this.json({ trip: this.trip, now: Date.now() / 1000 });
    if (path === "/v1/sections/taste/panel") return this.json({ section: "taste", objects: [this.tasteBlock()], generated: Date.now() / 1000 });
    if (path === "/v1/sections/calendar/panel") return this.json({ section: "calendar", objects: [this.calendar], generated: Date.now() / 1000 });
    if (path === "/v1/sections/groceries/panel") return this.json({ section: "groceries", objects: [this.groceriesBlock()], generated: Date.now() / 1000 });
    if (path === "/v1/act" && req.method === "POST") {
      const body = (await req.json()) as { module: string; action: string; args: Record<string, unknown> };
      if (body.module === "groceries") return this.groceriesAct(body.action, body.args);
      if (body.module === "taste") return this.tasteAct(body.action, body.args);
      if (body.module === "reminders" && body.action === "cancel") {
        this.reminders = this.reminders.filter((r) => r.id !== body.args.id);
        this.push({ kind: "panel", modules: ["reminders"] });
        return this.json({ ok: true, message: "cancelled", panel: null });
      }
      if (body.module === "meals") {
        if (body.action === "log" && body.args.chats === true && /\bchat\b/i.test(String(body.args.text ?? "")))
          return this.json({ ok: true, message: "", chat: { text: body.args.text, section: "meals", agent: "milim", where: ["Meal log field"], sent: false } });
        if (body.action === "remove") this.meals = this.meals.filter((m) => m.id !== body.args.id);
        if (body.action === "log") this.meals.push({ id: Date.now(), day: daysAgo(0), hour: 15, minute: 10, what: String(body.args.text ?? body.args.what ?? ""), kind: "meal", kcal: 540, nutrients: { protein_g: 24, carbs_g: 60, fat_g: 18 } });
        if (body.action === "target") {
          const { key, low, high } = body.args as { key: string; low: number | null; high: number | null };
          const { [key]: _, ...rest } = this.mealTargets;
          this.mealTargets = low === null && high === null ? rest : { ...rest, [key]: { low, high } };
        }
        if (body.action === "body") {
          const now = Date.now() / 1000;
          if (body.args.weight && Number(body.args.weight) < 20) return this.json({ detail: "the weight must be between 20 and 400 kg" }, 400);
          for (const kind of ["waist", "weight"] as const) if (kind in body.args) this.body[kind] = body.args[kind] ? [...this.body[kind], { value: Number(body.args[kind]), ts: now }] : this.body[kind].slice(0, -1);
          if ("goal" in body.args) this.body.goal = body.args.goal ? Number(body.args.goal) : null;
        }
        return this.json({ ok: true, message: "done", panel: null });
      }
      if (body.module !== "workout") return this.json({ detail: "no module" }, 404);
      const open = this.workout.find((w) => w.open);
      if (body.action === "close") {
        if (!open) return this.json({ detail: "no session is open" }, 400);
        open.open = false;
      } else {
        const exercise = String(body.args.exercise ?? open?.exercise ?? "push-ups");
        const reps = body.action === "sets" ? (body.args.reps as number[]) : [Number(body.args.did)];
        const effort = typeof body.args.effort === "string" ? (body.args.effort as FakeSession["effort"]) : undefined;
        const weight = typeof body.args.weight_kg === "number" ? body.args.weight_kg : undefined;
        const kind = body.args.weight_kind as FakeSession["kind"];
        if (!library.some((e) => e.id === exercise)) {
          const name = exercise.charAt(0).toUpperCase() + exercise.slice(1);
          (library as Entry[]).push({ id: exercise, name, group: String(body.args.group ?? "legs"), timed: body.args.timed === true });
        }
        if (open && open.exercise === exercise) {
          open.sets.push(...reps);
          if (effort) open.effort = effort;
        } else {
          if (open) open.open = false;
          this.workout.push({ id: `s-${this.workout.length + 1}`, exercise, sets: reps, at: "15:20", open: true, effort, weight, kind });
        }
        this.workoutRecent = [exercise, ...this.workoutRecent.filter((x) => x !== exercise)];
      }
      return this.json({ ok: true, message: "logged", panel: { objects: this.workoutPanel() } });
    }
    if (this.claudeMissing && path.startsWith("/v1/claude/")) return this.json({ detail: "not found" }, 404);
    if (path === "/v1/claude/auth") return this.json(this.claude);
    if (path === "/v1/claude/login" && req.method === "POST") {
      await Bun.sleep(this.claudeLoginMs);
      if (this.claudeLoginFails) {
        const detail = this.claudeLoginFails;
        this.claudeLoginFails = null;
        return this.json({ detail }, 502);
      }
      this.claude = { ...this.claude, signing_in: true, url: "https://example.com/claude-sign-in?state=demo" };
      return this.json({ url: this.claude.url });
    }
    if (path === "/v1/claude/login/code" && req.method === "POST") {
      const { code } = (await req.json().catch(() => ({}))) as { code?: string };
      await Bun.sleep(this.claudeCodeMs);
      if (!this.claude.signing_in) return this.json({ detail: "no sign-in is running, start again" }, 409);
      if ((code ?? "").trim() !== this.claudeCodeGood) return this.json({ detail: "claude did not take that code" }, 400);
      this.claude = { ...this.claude, signing_in: false, url: "", token: true };
      this.setClaudeNeeded(false);
      return this.json(this.claude);
    }
    if (path === "/v1/furigana" && req.method === "POST") {
      if (this.furiganaMissing) return this.json({ detail: "Not Found" }, 404);
      const { texts } = (await req.json()) as { texts: string[] };
      this.furiganaAsked.push(texts);
      if (this.readerMissing) return this.json({ ok: false, ruby: texts.map(() => []) });
      return this.json({ ok: true, ruby: texts.map((t) => this.ruby(t)) });
    }
    if (path === "/v1/japanese/words" && req.method === "POST") {
      const { texts } = (await req.json()) as { texts: string[] };
      this.wordsAsked.push(texts);
      return this.json({ ok: true, words: texts.map(fakeWords) });
    }
    if (path === "/v1/japanese/word" && req.method === "POST") {
      const { surface, reading, lemma } = (await req.json()) as { surface: string; reading: string; lemma: string };
      this.wordAsked.push(surface);
      return this.json({ ...fakeWord(surface, reading, lemma), practice: this.coach.standing(surface) ?? this.coach.standing(lemma), ...this.coach.teach(surface) });
    }
    if (path === "/v1/stt" && req.method === "POST") {
      this.sttHeard.push({ bytes: (await req.arrayBuffer()).byteLength, caller: req.headers.get("x-stt-for") ?? "" });
      return this.json({ text: this.sttSays, language: "en", backend: "fake" });
    }
    if (path === "/v1/speech" && req.method === "POST") {
      const { text } = (await req.json()) as { text: string };
      this.spoken.push(text);
      return new Response(new Uint8Array([82, 73, 70, 70, 36, 0, 0, 0, 87, 65, 86, 69]), { headers: { "Content-Type": "audio/wav" } });
    }
    if (path === "/v1/coach") return this.json(this.coach.view());
    if (path === "/v1/coach/words") return this.json(this.coach.words());
    if (path === "/v1/coach/words/add" && req.method === "POST") {
      const { word, reading, meaning } = (await req.json()) as { word: string; reading: string; meaning: string };
      this.coach.added.push({ word, reading: reading ?? "", meaning: meaning ?? "" });
      return this.json({ ok: true, colour: "new" });
    }
    if (path === "/v1/coach/settings") {
      if (req.method === "PUT") return this.json(this.coach.setSettings((await req.json()) as Record<string, unknown>));
      return this.json(this.coach.settings);
    }
    const clip = path.match(/^\/v1\/coach\/(model|take)\/([^/]+)$/);
    if (clip) {
      this.clipsAsked.push(`${clip[1]} ${decodeURIComponent(clip[2])}${url.searchParams.has("mora") ? ` ${url.searchParams.get("mora")}` : ""}`);
      return new Response(new Uint8Array([82, 73, 70, 70, 36, 0, 0, 0, 87, 65, 86, 69]), { headers: { "Content-Type": "audio/wav" } });
    }
    if (path === "/v1/coach/say") {
      this.clipsAsked.push(`say ${url.searchParams.get("text")}${url.searchParams.get("slow") ? " slow" : ""}`);
      return new Response(new Uint8Array([82, 73, 70, 70, 36, 0, 0, 0, 87, 65, 86, 69]), { headers: { "Content-Type": "audio/wav" } });
    }
    const coach = path.match(/^\/v1\/coach\/(start|stop|answer)$/);
    if (coach && req.method === "POST") {
      const body = (await req.json().catch(() => ({}))) as { text?: string; spoken?: unknown };
      this.answeredBy.push(body.spoken ?? null);
      const out = this.coach.take(coach[1], body.text ?? "");
      this.push({ kind: "coach", state: this.coach.on ? "asking" : "ended" });
      return this.json(out);
    }
    const setting = path.match(/^\/v1\/settings\/([^/]+)$/);
    if (setting) {
      const key = decodeURIComponent(setting[1]);
      if (req.method === "PUT") {
        const { value } = (await req.json()) as { value: string };
        this.settings.set(key, value);
        return this.json({ ok: true });
      }
      return this.json({ key, value: this.settings.get(key) ?? null });
    }
    if (path === "/v1/turns") {
      this.turnsAsked += 1;
      return this.json({ turns: this.liveTurns.map((t) => t.snapshot()) });
    }
    if (path === "/v1/busy") return this.json({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    if (path === "/v1/load") {
      this.loadAsked += 1;
      return this.json(this.load);
    }
    if (path === "/v1/facts") return this.json({ facts: this.facts.filter((f) => f.stage !== "let_go") });
    if (path === "/v1/memory") return this.json(this.memoryPage(url.searchParams.get("q") ?? ""));
    if (path === "/v1/memory/export") {
      const page = this.memoryPage("");
      const parts = page.groups.filter((g) => g.facts.length).map((g) => `## ${g.label}\n\n${g.facts.map((f) => `- ${f.text}`).join("\n")}`);
      return this.json({ markdown: `# What Diablo knows\n\n${parts.join("\n\n")}\n`, filename: "diablo-memory-2026-01-01.md", count: page.total });
    }
    const one = path.match(/^\/v1\/facts\/(\d+)(?:\/(forget|restore|confirm))?$/);
    if (one) {
      const at = this.facts.findIndex((f) => f.id === Number(one[1]));
      if (at < 0) return this.json({ detail: "no such fact" }, 404);
      const f = this.facts[at];
      const body = req.method === "GET" ? {} : ((await req.json().catch(() => ({}))) as { text?: string; reason?: string });
      const now = Date.now() / 1000;
      if (req.method === "GET") return this.json({ fact: this.detail(f), reasons: [{ id: "stale", label: "No longer true" }, { id: "contradicted", label: "Never true" }] });
      let next: MemoryFact;
      if (req.method === "PATCH") {
        if (!body.text?.trim()) return this.json({ detail: "empty text" }, 400);
        next = { ...f, text: body.text.trim(), told: true, edited: now, ts: now };
      } else if (one[2] === "forget") {
        if (!["stale", "contradicted", "replaced"].includes(body.reason ?? "")) return this.json({ detail: "bad reason" }, 400);
        next = { ...f, let_go: now, reason: body.reason ?? null };
      } else if (one[2] === "restore") next = { ...f, let_go: null, reason: null, replaced_by: null };
      else next = { ...f, told: true, let_go: null, reason: null };
      this.facts[at] = restage(next);
      this.push({ kind: "memory", change: one[2] ?? "edited", id: f.id });
      return this.json({ fact: this.facts[at] });
    }
    const device = path.match(/^\/v1\/devices\/(\d+)$/);
    if (device && req.method === "DELETE") {
      this.revoked.push(Number(device[1]));
      return this.json({ ok: true });
    }
    return this.json({ detail: "not found" }, 404);
  }

  /** A turn that takes `chatDelayMs`, told to the stream the way the hub tells it. Answers what ends it, once its reply is stored. */
  private async writeOut(turn: FakeTurn, text: string) {
    if (this.noteFirst) {
      for (const piece of pieces(this.noteFirst, this.writeSize)) {
        turn.write(piece);
        await Bun.sleep(this.writeMs);
      }
      turn.aside(this.noteFirst);
      turn.step("WebSearch: example shelf", "the web");
      await Bun.sleep(this.writeMs * 4);
      this.noteFirst = null;
    }
    for (const piece of pieces(text, this.writeSize)) {
      turn.write(piece);
      await Bun.sleep(this.writeMs);
    }
  }

  private async slowTurn(sectionId: string): Promise<(state: "done" | "failed") => void> {
    const conv = sectionId === "diablo" ? "main" : `sec-${sectionId}`;
    const turn: BusyTurn = { id: Date.now(), conv, origin: "phone", since: Date.now() / 1000, words: "thinking", step: "" };
    this.busy = [...this.busy, turn];
    this.push({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    this.push({ kind: "turn", section: sectionId, state: "thinking" });
    await new Promise((r) => setTimeout(r, this.chatDelayMs / 2));
    turn.words = "the lights";
    turn.step = "hue_light: corner lamp";
    this.push({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    this.push({ kind: "turn", section: sectionId, state: "doing", step: turn.step, tool: "lights" });
    await new Promise((r) => setTimeout(r, this.chatDelayMs / 2));
    return (state) => {
      this.busy = this.busy.filter((b) => b !== turn);
      this.push({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
      this.push({ kind: "turn", section: sectionId, state });
    };
  }

  memoryPage(q: string) {
    const term = q.trim().toLowerCase();
    const found = this.facts.filter((f) => !term || f.text.toLowerCase().includes(term));
    const when = (f: MemoryFact) => f.let_go ?? f.ts;
    const groups = STAGES.map((stage) => {
      const facts = found.filter((f) => f.stage === stage).sort((a, b) => when(b) - when(a));
      return { stage, label: STAGE_LABEL[stage], count: facts.length, facts };
    });
    const counts = Object.fromEntries(STAGES.map((st) => [st, this.facts.filter((f) => f.stage === st).length])) as Record<Stage, number>;
    return { q, total: this.facts.length - counts.let_go, counts, groups, reasons: [{ id: "stale", label: "No longer true" }, { id: "contradicted", label: "Never true" }] };
  }

  private detail(f: MemoryFact) {
    const channel: Record<string, string> = { telegram: "On Telegram", phone: "In the app", voice: "Out loud" };
    const sources: FactSource[] = f.sources
      .map((id) => this.messages.find((m) => m.id === id))
      .filter((m): m is Message & { section: string } => !!m)
      .reverse()
      .map((m) => {
        const via = String(m.meta?.via ?? "phone");
        return { id: m.id, ts: m.ts, role: m.role, who: m.role === "user" ? "You" : "Me", channel: via, channel_label: channel[via] ?? "", section: m.section, text: m.text };
      });
    const newer = f.replaced_by ? this.facts.find((x) => x.id === f.replaced_by) : null;
    return {
      ...f,
      sources,
      replacement: newer ? { id: newer.id, text: newer.text } : null,
      replaces: this.facts.filter((x) => x.replaced_by === f.id).map((x) => ({ id: x.id, text: x.text })),
    };
  }

  groceriesBlock(): Block {
    const rows = (state: string) => this.groceries.filter((x) => x.state === state).map(({ id, name }) => ({ id, name }));
    const listed = new Set(this.groceries.filter((x) => x.state === "need" || x.state === "got").map((x) => x.name.toLowerCase()));
    return { kind: "groceries", title: "Groceries", need: rows("need"), got: rows("got"), home: rows("home"), often: this.groceriesOften.filter((o) => !listed.has(o.name.toLowerCase())) };
  }

  tasteBlock(): Block {
    const people: { person: string; key: string; own: boolean; groups: { category: string; entries: Record<string, unknown>[] }[] }[] = [];
    for (const t of this.tastes) {
      let p = people.find((x) => x.person === t.person);
      if (!p) people.push((p = { person: t.person, key: t.person.toLowerCase(), own: t.person === "Marcus", groups: [] }));
      let g = p.groups.find((x) => x.category === t.category);
      if (!g) p.groups.push((g = { category: t.category, entries: [] }));
      g.entries.push({ id: t.id, item: t.item, context: t.context, stance: t.stance, note: t.note, certainty: t.certainty, aspiration: t.aspiration, source: "said", updated: 0 });
    }
    return { kind: "taste", title: "Taste", owner: "Marcus", people };
  }

  private tasteAct(action: string, args: Record<string, unknown>) {
    const text = (v: unknown) => (typeof v === "string" ? v : "");
    const fields = (row: (typeof this.tastes)[number]) => {
      for (const k of ["item", "context", "person", "category", "stance", "note"] as const) if (k in args) row[k] = text(args[k]);
      if ("aspiration" in args) row.aspiration = args.aspiration === "none" ? "" : text(args.aspiration);
    };
    if (action === "add") {
      const row = { id: Math.max(0, ...this.tastes.map((x) => x.id)) + 1, person: "Marcus", category: "food", item: "", context: "", stance: "like", note: "", certainty: "high", aspiration: "" };
      fields(row);
      this.tastes.push(row);
    } else if (action === "update") {
      const row = this.tastes.find((x) => x.id === args.id);
      if (row) fields(row);
    } else if (action === "remove") {
      this.tastes = this.tastes.filter((x) => x.id !== args.id);
    }
    return this.json({ ok: true, message: "done", panel: { objects: [this.tasteBlock()] } });
  }

  private groceriesAct(action: string, args: Record<string, unknown>) {
    const next: Record<string, string> = { bought: "got", unbought: "need", remove: "dropped", used: "used", tossed: "tossed" };
    if (action === "add") {
      const name = String(args.name ?? "").trim();
      if (!name) return this.json({ detail: "nothing to add" }, 502);
      if (!this.groceries.some((x) => x.state === "need" && x.name.toLowerCase() === name.toLowerCase()))
        this.groceries.push({ id: this.groceries.length + 1, name: name.charAt(0).toUpperCase() + name.slice(1), state: "need" });
    } else if (action === "clear") {
      for (const x of this.groceries) if (x.state === "got") x.state = "home";
    } else if (next[action]) {
      const row = this.groceries.find((x) => x.id === args.id);
      if (!row) return this.json({ detail: "no such item" }, 502);
      row.state = next[action] as typeof row.state;
    } else return this.json({ detail: "no action" }, 400);
    return this.json({ ok: true, message: "done", panel: { objects: [this.groceriesBlock()] } });
  }
}

type Entry = { id: string; name: string; group: string; timed: boolean };

export type FakeSession = { id: string; exercise: string; sets: number[]; at: string; open: boolean; effort?: "easy" | "normal" | "hard"; day?: string; weight?: number; kind?: "total" | "added" | "assisted" };

function daysAgo(n: number): string {
  const d = new Date(Date.now() - n * 86400_000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** A stand-in for the hub's plain words: bouncing on toes is toe bounces, a vague "thing" is the newest exercise. */
export function fakeResolve(text: string, recent: string[]) {
  const byId = new Map((library as Entry[]).map((e) => [e.id, e]));
  const card = (id: string) => {
    const e = byId.get(id);
    return e ? { id: e.id, name: e.name, group: e.group, timed: e.timed, known: true } : null;
  };
  const low = text.toLowerCase();
  const out = (match: ReturnType<typeof card> | { id: string; name: string; group: string; timed: boolean; known: boolean }, also: string[], sure: number) =>
    ({ kind: "exercise", text, match, also: also.map(card).filter(Boolean), sure, by: "diablo" });
  if (/bounc|toes|hop/.test(low)) return out({ id: "toe bounces", name: "Toe bounces", group: "legs", timed: false, known: false }, ["calf raises", "jump rope"], 0.8);
  if (/hang|bar/.test(low)) return out(card("hanging knee raises") ?? card("pull-ups"), ["pull-ups", "dead hang"], 0.6);
  if (/thing/.test(low)) return out(card(recent[0] ?? "push-ups"), recent.slice(1, 3), 0.4);
  const hit = (library as Entry[]).find((e) => low.split(/\s+/).some((w) => w.length > 3 && e.name.toLowerCase().includes(w)));
  return hit ? out(card(hit.id), [], 0.5) : { kind: "exercise", text, match: null, also: [], sure: 0, by: "search" };
}

export function workoutBars(days: Record<string, number[]>, today: FakeSession[]): Block {
  const n = days.push.length;
  const dates = Array.from({ length: n }, (_, i) => daysAgo(n - 1 - i));
  const byId = new Map((library as Entry[]).map((e) => [e.id, e]));
  const series = ["push", "pull", "legs", "core"].map((g) => {
    const values = [...days[g]];
    values[n - 1] = today.filter((w) => byId.get(w.exercise)?.group === g).reduce((k, w) => k + w.sets.length, 0);
    return { name: g, values };
  });
  return { kind: "bars", title: "Sets a day", labels: dates.map((d) => d.slice(8)), dates, unit: "set", series, stacked: true };
}

export function workoutLogger(sessions: FakeHub["workout"], recentIds: string[], past: FakeSession[] = []): Block {
  const byId = new Map((library as Entry[]).map((e) => [e.id, e]));
  const view = (w: FakeSession) => {
    const e = byId.get(w.exercise) ?? { name: w.exercise, timed: false };
    return {
      id: w.id, exercise: w.exercise, name: e.name, timed: e.timed, sets: w.sets, at: w.at, open: w.open,
      ...(w.effort ? { effort: w.effort } : {}), ...(w.day ? { day: w.day } : { day: daysAgo(0) }),
      ...(w.weight ? { weight_kg: w.weight, weight_kind: w.kind ?? "total" } : {}),
    };
  };
  const history: Record<string, unknown[]> = {};
  for (const w of [...[...sessions].reverse(), ...past]) (history[w.exercise] ??= []).push(view(w));
  const open = sessions.find((w) => w.open);
  const recent = recentIds.map((id) => byId.get(id)!).filter(Boolean);
  const defaults = ["push-ups", "squats", "inverted rows", "plank", "lunges", "sit-ups", "glute bridges", "burpees"]
    .filter((id) => !recentIds.includes(id))
    .map((id) => byId.get(id)!);
  const last = sessions[sessions.length - 1];
  return {
    kind: "sets",
    title: "Sets and reps",
    current: open ? { ...view(open), suggest: open.sets[open.sets.length - 1] } : null,
    last: last ? { exercise: last.exercise, name: byId.get(last.exercise)!.name, did: last.sets[last.sets.length - 1], timed: byId.get(last.exercise)!.timed } : null,
    today: [...sessions].reverse().map(view),
    sets_today: sessions.reduce((n, w) => n + w.sets.length, 0),
    recent,
    defaults,
    library,
    history,
    plan: { day: daysAgo(0), weekday: "", focus: "pull", label: "Pull day", reason: "", rest: false, gentle: false, sore_parts: [], sore_tendons: [], hurting_tendons: [], hurting_muscles: [], goals: [] },
    next: [
      { at: "16:30", exercise: "pull-ups", name: "Pull-ups", group: "pull", sets: 3, reps: 6, timed: false },
      { at: "18:15", exercise: "plank", name: "Plank", group: "core", sets: 3, reps: 45, timed: true },
      { at: "19:45", exercise: "calf raises", name: "Calf raises", group: "legs", sets: 3, reps: 15, timed: false },
    ],
  };
}

export function question(id: string, extra: Partial<Question> = {}): Question {
  return {
    kind: "question",
    id,
    header: "Lamp",
    question: "Dim the desk lamp?",
    options: [{ label: "Yes" }, { label: "No" }],
    recommended: 0,
    multi: false,
    allow_text: false,
    state: "pending",
    section: "diablo",
    message: null,
    conv: "main",
    ...extra,
  };
}

export function rule(id: number, kind: string, target: string, label: string, created: number, uses = 0): ApprovalRule {
  return { id, kind, target, detail: "", name: "", label, created, since: "28 Nov 2026", source: "question q0", uses, last_used: null, revoked: null };
}

export function task(id: string, state: Task["state"], extra: Partial<Task> = {}): Task {
  return {
    id,
    title: "Fix the example",
    kind: "partner",
    machine: "box",
    state,
    step: "",
    started_at: 1,
    finished_at: null,
    seen_at: null,
    updated_at: 1,
    links: { pr: "", pr_number: null, pr_state: "", issue: "", thread: "" },
    result: "",
    source: "tool",
    ...extra,
  };
}

/** Waits until `check` holds, or fails after `ms`. */
export async function until(check: () => boolean, ms = 3000): Promise<void> {
  const end = Date.now() + ms;
  while (!check()) {
    if (Date.now() > end) throw new Error("timed out waiting");
    await new Promise((r) => setTimeout(r, 10));
  }
}

export function seedMilim(hub: FakeHub) {
  hub.say("Add oat milk to the list", "diablo", "user", { persona: "milim" });
  hub.say("Done! Oat milk is on the list, right under the eggs.", "diablo", "assistant", { persona: "milim" });
  hub.say("It is on the list too, and a second line follows it.", "diablo", "assistant", { persona: "milim" });
  hub.say("And merge the example build when it is green", "diablo", "user");
  hub.say("I will merge it the moment it is green, sir.", "diablo", "assistant", { persona: "diablo" });
}

/** Replies with expression cues: one Fish acted, one a backup voice said without them. Invented. */
export function seedCues(hub: FakeHub) {
  const fish = (text: string) => ({ engine: "fish", model: "s3-pro", cues: true, text });
  const said = (text: string, expressive: string, persona: string, voice: object) =>
    Object.assign(hub.say(text, "diablo", "assistant", { persona }), { expressive, voice });
  hub.say("Is the example build done?", "diablo", "user");
  const done = "[satisfied] It is, sir. All forty tests passed, [break] and <soft>nobody had to be woken</soft>.";
  said("It is, sir. All forty tests passed, and nobody had to be woken.", done, "diablo", fish(done));
  hub.say("Milim, what is left on the list?", "diablo", "user", { persona: "milim" });
  const left = "[happy] Only two things! [chuckling] Oat milk, and the cake you keep forgetting.";
  said("Only two things! Oat milk, and the cake you keep forgetting.", left, "milim", fish(left));
  hub.say("Dim the lamp", "diablo", "user");
  said("The lamp is at thirty percent, sir.", "[calm] The lamp is at thirty percent, sir.", "diablo",
    { engine: "kokoro", model: "kokoro-v1.0", cues: false, text: "The lamp is at thirty percent, sir." });
}

/** Where a line came from, shaped the way hub/origin.py stores it. Every value is invented. */
export const ORIGINS = {
  ears: {
    client: "ears", device: "deskbox", kind: "desktop", input: "voice", title: "Spoken at deskbox",
    rows: [{ label: "Device", value: "deskbox" }, { label: "Client", value: "Ears" }, { label: "Input", value: "Spoken" }],
    attached: [
      { kind: "lock", label: "Screen lock", value: "Unlocked" },
      { kind: "screen_text", label: "On screen", value: "Focused: Example Editor, notes.md" },
      { kind: "desktop", label: "Desktop", value: "4 windows open, 1 media player" },
      { kind: "transcript", label: "Transcribed by", value: "Whisper" },
    ],
  },
  phone: {
    client: "phone", device: "Test Fold", kind: "phone", input: "typed", title: "Phone app on Test Fold",
    rows: [{ label: "Device", value: "Test Fold" }, { label: "Client", value: "Phone app" }, { label: "Input", value: "Typed" }],
    attached: [{ kind: "location", label: "Location", value: "Example Park, 5 min before" }],
  },
  assist: {
    client: "assist", device: "Test Fold", kind: "phone", input: "voice", title: "Spoken to the phone assistant on Test Fold",
    rows: [{ label: "Device", value: "Test Fold" }, { label: "Client", value: "Phone assistant" }, { label: "Input", value: "Spoken" }],
    attached: [
      { kind: "screen_text", label: "On screen", value: "Example Maps | Route to Example Park" },
      { kind: "screenshot", label: "Screenshot", value: "Included" },
      { kind: "transcript", label: "Transcribed by", value: "Hub" },
    ],
  },
  launcher: {
    client: "launcher", device: "lapbox", kind: "laptop", input: "typed", title: "Launcher on lapbox",
    rows: [{ label: "Device", value: "lapbox" }, { label: "Client", value: "Launcher" }, { label: "Input", value: "Typed" }],
    attached: [{ kind: "lock", label: "Screen lock", value: "Unlocked" }],
  },
};

/**
 * A day in the hub, for looking at the app on an emulator or in a browser: a conversation with
 * steps, Markdown and an ask inline, a single and a multi question and a mail approval waiting,
 * running and waiting work, and a turn in progress. Every value is invented.
 */
export function seed(hub: FakeHub, now = Date.now() / 1000) {
  seedMemory(hub, now);
  hub.say("What should I do after the rows?", "workout", "user", { origin: ORIGINS.phone });
  hub.say("Pull-ups next, sir: three sets of six. Yesterday's felt hard, so hold the count and keep the five kilos.", "workout", "assistant");
  hub.say("Turn the corner lamp blue", "diablo", "user", { origin: ORIGINS.ears });
  hub.say("Done, sir. The corner lamp is blue, the others are off.", "diablo", "assistant", { steps: [{ step: "hue_light: corner lamp", tool: "lights" }] });
  hub.say("Open the route to the park", "diablo", "user", { origin: ORIGINS.assist });
  hub.say("The route is open on your phone, sir.", "diablo", "assistant");
  hub.say("Is the laptop build done?", "diablo", "user", { origin: ORIGINS.launcher });
  hub.say("Not yet, sir. About two minutes.", "diablo", "assistant");
  hub.say("How is the example build?", "diablo", "user", { origin: ORIGINS.phone });
  const reply = hub.say(
    "Halfway. **About four minutes**, then I'll merge it if you say so.\n\n- tests pass on `main`\n- one review finding left, a *small* one",
    "diablo",
    "assistant",
    { steps: [{ step: "Bash: buildq status", tool: "a command" }, { step: "t3_thread_read on box: example", tool: "T3 on box" }] },
  );
  const merge = question("q00000001", {
    header: "Merge",
    question: "Merge #42 into main?",
    options: [{ label: "Merge" }, { label: "Later" }],
    recommended: 0,
    message: reply.id,
    created: now - 120,
    approval: {
      fields: [
        { label: "Repo", value: "example/widgets" },
        { label: "Pull request", value: "#42 Fix the example build" },
      ],
      body: "",
      cut: false,
      approve: 0,
      always: true,
      kind: "merge_pr",
      target: "example/widgets",
      scope: "Merge pull requests in example/widgets",
      always_label: "Always merge pull requests in example/widgets",
    },
  });
  reply.meta = { ...reply.meta, objects: [merge] };
  const rooms = question("q00000002", {
    header: "Question",
    question: "Which rooms should the den show first?",
    options: [
      { label: "Workout", description: "Sets today and the logger" },
      { label: "Groceries", description: "What to buy, ticked in the shop" },
      { label: "Lights", description: "The lamps and their colours" },
    ],
    recommended: 1,
    multi: true,
    allow_text: true,
    created: now - 600,
  });
  const mail = question("q00000003", {
    header: "Mail",
    question: "Send the reply to Alex Example?",
    options: [{ label: "Send it" }, { label: "Don't send" }],
    recommended: null,
    conv: "mail-approval-3",
    created: now - 1800,
    approval: {
      fields: [
        { label: "To", value: "Alex Example <alex@example.com>" },
        { label: "Subject", value: "Re: Friday" },
      ],
      body: "Hi Alex,\n\nFriday at ten works. I will bring the drawings and the sample board.\n\nDiablo",
      cut: false,
      approve: 0,
      always: true,
      kind: "mail.reply",
      target: "alex@example.com",
      scope: "Reply to Alex Example past the limit",
      always_label: "Always reply to Alex Example past the limit",
    },
  });
  const lamp = question("q00000004", { state: "answered", answer: { choices: [0], labels: ["Yes"], at: now - 7200 }, created: now - 7300 });
  const ruled = question("q00000005", {
    header: "Merge",
    question: "Merge #41 into main?",
    options: [{ label: "Merge" }, { label: "Later" }],
    state: "answered",
    answer: { choices: [0], labels: ["Merge"], source: "always", rule: 1, because: "Approved because you said always on 28 Nov 2026.", at: now - 5400 },
    created: now - 5400,
  });
  hub.questions = [merge, rooms, mail, lamp, ruled];
  hub.rules = [
    rule(2, "send_mail", "sam@example.com", "Send mail to Sam Example", now - 3600),
    rule(1, "merge_pr", "example/gadgets", "Merge pull requests in example/gadgets", now - 86400, 3),
  ];
  hub.tasks = [
    { ...task("t-mail", "working"), title: "Sorting mail", step: "Reading the inbox", started_at: now - 240, updated_at: now - 30 },
    {
      ...task("t-build", "waiting"),
      title: "Example build",
      step: "Waiting on you",
      started_at: now - 900,
      updated_at: now - 60,
      links: { pr: "https://example.com/pr/42", pr_number: 42, pr_state: "open", issue: "", thread: "" },
      ask: {
        kind: "question",
        id: "req-1",
        header: "Ship",
        question: "Ship it tonight or after the review?",
        options: [
          { label: "Tonight", description: "Live in ten minutes, fixes follow" },
          { label: "After review", description: "Two findings are still open, both small", recommended: true },
          { label: "Drop it", description: "Close the PR, keep the branch" },
        ],
        multi: false,
        more: 0,
      },
    },
    { ...task("t-backup", "queued"), title: "Nightly backup", started_at: null, updated_at: now - 100 },
    { ...task("t-fix", "done"), title: "Fix the example", result: "Merged", started_at: now - 3000, finished_at: now - 600, updated_at: now - 600 },
  ];
  hub.busy = [{ id: 1, conv: "main", origin: "voice", since: now - 40, words: "checking mail", step: "mail_read: inbox" }];
  const due = (s: number) => new Date((now + s) * 1000).toISOString().replace(/\.\d+Z$/, "Z");
  hub.reminders = [
    { id: 1, text: "Feed the sourdough starter", kind: "message", repeats: "once", next_due_utc: due(38 * 60 + 12) },
    { id: 2, text: "Call the example plumber about the boiler", kind: "message", repeats: "once", next_due_utc: due(5 * 3600 + 20 * 60) },
    { id: 3, text: "Stretch", kind: "message", repeats: "daily", next_due_utc: due(26 * 3600) },
    { id: 4, text: "Water the plants", kind: "message", repeats: "weekly", next_due_utc: due(3 * 86400 + 2 * 3600) },
  ];
}

/** The Work page full: asks short, long, open and bare, work running and queued, failed and done, with long titles. Every value is invented. */
export function seedWork(hub: FakeHub, now = Date.now() / 1000) {
  const pr = (n: number, pr_state = "open") => ({ pr: `https://example.com/pr/${n}`, pr_number: n, pr_state, issue: "", thread: "" });
  const ask = (id: string, question: string, options: { label: string; description?: string; recommended?: boolean }[], multi = false) => ({ kind: "question", id, header: "", question, options, multi, more: 0 });
  hub.tasks = [
    {
      ...task("w-ship", "waiting"),
      title: "Example build",
      started_at: now - 900,
      updated_at: now - 60,
      links: pr(42),
      ask: ask("r1", "Ship it tonight or after the review?", [{ label: "Tonight" }, { label: "After review", recommended: true }, { label: "Drop it" }]),
    },
    { ...task("w-yes", "waiting"), title: "Sort the sample photos", started_at: now - 5400, updated_at: now - 1500, ask: ask("r2", "Delete the 14 blurred ones?", [{ label: "Delete" }, { label: "Keep" }]) },
    {
      ...task("w-long", "waiting"),
      title: "Move the example shop's old orders into the new table without taking the shop offline while customers are buying",
      started_at: now - 7200,
      updated_at: now - 2400,
      ask: ask("r3", "Two of the old orders have no customer on them. The new table needs one for every order, so they cannot move as they are. Which way do you want it?", [
        { label: "Give both a placeholder customer named Unknown", recommended: true },
        { label: "Leave both behind in the old table for now" },
        { label: "Stop and show me the two orders first" },
      ]),
    },
    { ...task("w-words", "waiting"), title: "Name the sample app", started_at: now - 9000, updated_at: now - 3000, ask: ask("r4", "What should it be called?", []) },
    { ...task("w-bare", "waiting"), title: "Check the example printer", step: "Waits on you", started_at: now - 9600, updated_at: now - 3300 },
    { ...task("w-mail", "working"), title: "Sorting mail", step: "Reading the inbox", started_at: now - 42, updated_at: now - 5 },
    { ...task("w-tests", "working"), title: "Make the sample game's tests pass on the slow machine as well as the fast one, every time", step: "I found the timer that fires twice, so I am writing a test that catches it before I change anything else", started_at: now - 1440, updated_at: now - 30, links: pr(57) },
    { ...task("w-report", "working"), title: "Example report", step: "Running python", started_at: now - 9300, updated_at: now - 90, machine: "a-computer-with-a-long-name" },
    { ...task("w-backup", "queued"), title: "Nightly backup", started_at: null, updated_at: now - 100 },
    { ...task("w-index", "queued"), title: "Index the sample library", started_at: null, updated_at: now - 200 },
    { ...task("w-site", "failed"), title: "Publish the example site", result: "The upload stopped twice at the same file, so nothing went live and the old version is still up", started_at: now - 4000, finished_at: now - 2300, updated_at: now - 2300, links: pr(61) },
    { ...task("w-fix", "done"), title: "Fix the example", result: "Merged", started_at: now - 3000, finished_at: now - 600, updated_at: now - 600, links: pr(40, "merged") },
    {
      ...task("w-recipes", "done"),
      title: "Collect the sample recipes from the three old notebooks and put them in one list sorted by season",
      result: "48 recipes in one list. Six were in two notebooks, and I kept the newer one each time. Two pages could not be read and are marked at the end of the list with a photo of each page",
      started_at: now - 14000,
      finished_at: now - 7400,
      updated_at: now - 7400,
    },
    { ...task("w-lamp", "done"), title: "Order a lamp", result: "", started_at: now - 20100, finished_at: now - 20000, updated_at: now - 20000, machine: "" },
  ];
}

/**
 * What he remembers, in every stage, and the lines it came from: one heard long ago, far behind
 * the newest page, so opening it fetches back through Talk. Every value is invented.
 */
export function seedMemory(hub: FakeHub, now = Date.now() / 1000) {
  const day = 86400;
  const line = (text: string, ago: number, role = "user", via = "phone") => {
    const m = hub.say(text, "diablo", role, { via });
    m.ts = now - ago;
    return m.id;
  };
  const walk = line("I walk the example dog before work, every morning", 40 * day, "user", "voice");
  const tea = line("Switched to green tea, coffee keeps me up", 9 * day, "user", "telegram");
  const walkAgain = line("Back from the walk with the dog", 6 * day);
  const shortReplies = line("Keep your replies short, the first line first", 3 * day, "user", "telegram");
  const sam = line("Sam Example is moving in next month", 2 * day);
  const build = line("Builds go through the build queue, never straight on the box", 1 * day);
  const fold = line("I read the app folded most of the time", 5 * 3600);
  for (let i = 0; i < 105; i++) {
    line("Turn the desk lamp a little warmer", 30 * 3600 - i * 60);
    line("Done, sir.", 30 * 3600 - i * 60 - 5, "assistant");
  }
  hub.facts = [
    fact(1, "Marcus reads the app folded most of the time", { ts: now - 5 * 3600, sources: [fold] }),
    fact(2, "Sam Example is moving in next month", { ts: now - 2 * day, sources: [sam] }),
    fact(3, "Marcus is learning to make sourdough bread at home on weekends, and wants reminders to feed the starter on Friday evenings", { ts: now - 4 * day }),
    fact(4, "Marcus walks the example dog before work every morning", { heard: 2, ts: now - 6 * day, sources: [walk, walkAgain] }),
    fact(5, "Marcus drinks green tea, not coffee", { heard: 3, ts: now - 9 * day, sources: [tea] }),
    fact(6, "Prefers short replies, the first line first", { told: true, ts: now - 3 * day, sources: [shortReplies] }),
    fact(7, "Builds go through the build queue", { told: true, ts: now - 1 * day, sources: [build] }),
    fact(8, "Trains push-ups, goal 100 a day", { told: true, edited: now - 7 * day, ts: now - 7 * day }),
    fact(9, "Marcus drinks his coffee black", { heard: 2, ts: now - 40 * day, let_go: now - 9 * day, reason: "replaced", replaced_by: 5 }),
    fact(10, "Marcus works nights at the example bakery", { ts: now - 90 * day, let_go: now - 20 * day, reason: "stale" }),
  ];
}

export function seedGroups(hub: FakeHub, now = Date.now() / 1000) {
  const at = (back: number, h: number, m: number) => {
    const d = new Date(now * 1000);
    return new Date(d.getFullYear(), d.getMonth(), d.getDate() - back, h, m).getTime() / 1000;
  };
  hub.messages = [];
  for (let back = 9; back > 2; back--)
    for (let i = 0; i < 6; i++) {
      hub.say(`Note ${i + 1} for the example project`, "diablo", "user").ts = at(back, 9 + i, 10);
      hub.say(`Noted, sir. That makes ${i + 1} today.`, "diablo", "assistant").ts = at(back, 9 + i, 11);
    }
  const lines: [number, number, number, string, string, Record<string, unknown>?][] = [
    [2, 18, 40, "user", "What did the example shop say about the chair?"],
    [2, 18, 41, "assistant", "It ships Friday, sir."],
    [2, 18, 43, "assistant", "They apologise for the wait and take the delivery fee off."],
    [1, 9, 12, "user", "Morning. Is the example parcel on its way?"],
    [1, 9, 13, "user", "And did Alex Example write back?"],
    [1, 9, 13, "assistant", "The parcel left the depot an hour ago, sir."],
    [1, 9, 14, "assistant", "Alex wrote at eight. The plan stands."],
    [1, 9, 16, "assistant", "I can read you the whole message if you want it."],
    [1, 9, 17, "assistant", "I already put the kettle picture in your notes!", { persona: "milim" }],
    [1, 9, 18, "assistant", "The blue one, like you asked.", { persona: "milim" }],
    [1, 9, 24, "assistant", "And a red one, just in case.", { persona: "milim" }],
    [1, 21, 5, "user", "Turn the corner lamp blue"],
    [1, 21, 5, "assistant", "Done, sir. The corner lamp is blue, the others are off."],
  ];
  for (const [back, h, m, role, text, meta] of lines) hub.say(text, "diablo", role, meta).ts = at(back, h, m);
}

export async function fakeSay(hub: FakeHub, req: Request): Promise<Response> {
  const { text, role, persona, section: id, ago } = (await req.json().catch(() => ({}))) as { text?: string; role?: string; persona?: string; section?: string; ago?: number };
  const m = hub.say(text ?? "Hello, sir.", id ?? "diablo", role ?? "assistant", persona ? { persona } : {});
  if (ago) m.ts -= ago;
  hub.push({ kind: "message", section: id ?? "diablo", id: m.id });
  return Response.json({ id: m.id, read: hub.reads });
}

/**
 * A conversation spread over days, so the day lines show: one from nine days back, the past week
 * by weekday, yesterday evening and this morning, and nothing else. Every line invented.
 */
export function seedDays(hub: FakeHub, now = Date.now() / 1000) {
  const day = 86400;
  hub.messages = [];
  const lines: [number, string, string][] = [
    [9 * day + 3600, "user", "Is the example parcel on its way?"],
    [9 * day + 3540, "assistant", "It left the depot this morning, sir. Thursday by noon."],
    [5 * day + 7200, "user", "Remind me to water the plants at six"],
    [5 * day + 7180, "assistant", "Done, sir. Six o'clock, every day."],
    [2 * day, "user", "What did the example shop say about the chair?"],
    [2 * day - 30, "assistant", "It ships Friday, sir. They apologise for the wait."],
    [day, "user", "What's on tomorrow?"],
    [day - 25, "assistant", "A quiet day, sir: one call at ten and the gym after."],
    [1800, "user", "Turn the corner lamp blue"],
    [1790, "assistant", "Done, sir. The corner lamp is blue, the others are off."],
  ];
  for (const [ago, role, text] of lines) hub.say(text, "diablo", role).ts = now - ago;
}

/** A long reply with everything Markdown gives him, and a few short lines after it. Invented. */
export function seedJapanese(hub: FakeHub) {
  hub.say("How do I say the weather is nice?", "diablo", "user");
  hub.say("今日はいい天気ですね。\n\nThat is how you say the weather is nice today, sir.\n\n大丈夫、すぐに行きます。 means no trouble, I am coming right away. Try `天気` in a sentence.", "diablo", "assistant");
  hub.say("明日は雨ですか", "diablo", "user");
  hub.say("明日は雨です。 Take an umbrella, sir.", "diablo", "assistant");
}

export function seedLong(hub: FakeHub) {
  hub.say("Plan the shelf for me, and what it costs", "diablo", "user");
  hub.say(
    [
      "## The shelf",
      "Three boards on the long wall, **220 cm** wide. The middle one carries the weight, so it gets the *oak*. The drawing is at [example.com/shelf](https://example.com/shelf).",
      "1. Cut the boards to 220 cm\n2. Sand them, twice\n3. Oil them and wait a day",
      "- [x] Boards measured\n- [ ] Brackets bought",
      "| Part | Price | Where |\n|---|---|---|\n| Oak board | 310 kr | Example Timber |\n| Brackets | 96 kr | Sometown Tools |",
      "```sh\nshelf plan --width 220 --boards 3 --wood oak --out plan.pdf\n```",
      "> The wall is plaster. Use the long anchors.",
      "Say the word and I order the brackets with `shelf order`.",
    ].join("\n\n"),
    "diablo",
    "assistant",
    { steps: [{ step: "WebSearch: oak board price", tool: "the web" }, { step: "Read: shelf.md", tool: "reading files" }] },
  );
  hub.say("Order them", "diablo", "user");
  hub.say("And remind me on Friday to pick up the boards from the timber place before they close", "diablo", "user");
  hub.say("Ordered, sir.", "diablo", "assistant");
  hub.say("I'll remind you on Friday at three.", "diablo", "assistant");
}

const HISTORY = [
  "The shelf takes **three** oak boards, each 220 cm. Oil them twice and leave a day between.",
  "## Tomorrow\n\n- 09.00 Dentist, *Example Street 12*\n- 11.30 Lunch with Alex Example\n- 15.00 Pick up the boards\n\nThe rest of the day is free.",
  "| Part | Price |\n|---|---|\n| Oak board | 310 kr |\n| Brackets | 96 kr |\n\nThat is 406 kr in all.",
  "Done, sir.",
  "It rains until noon, then clears. Take the bicycle after lunch, and the coat before it.\n\nThe wind turns west in the evening.",
];

export function seedHistory(hub: FakeHub, turns: number) {
  for (let i = 1; i <= turns; i++) {
    hub.say(`Question ${i}, and a few words more about it`, "diablo", "user");
    hub.say(HISTORY[i % HISTORY.length], "diablo", "assistant");
  }
}

export const LONG_REPLY = HISTORY.slice(0, 3).concat(HISTORY[4], HISTORY[1], HISTORY[0], HISTORY[4], HISTORY[2], HISTORY[4], HISTORY[0], HISTORY[4]).join("\n\n");

/** An invented two leg booking, the outbound cancelled with the airline's options, as emit_object kind flight sends it. */
export function flightBlock(): Record<string, unknown> {
  return {
    kind: "flight",
    airline: "Example Air",
    booking: "ABC123",
    passengers: ["Alex Example", "Sam Example"],
    status: "cancelled",
    legs: [
      {
        flight: "EX 1234",
        date: "2026-12-12",
        from: { code: "OSL", city: "Oslo", terminal: "2", gate: "B12" },
        to: { code: "LIS", city: "Lisbon", terminal: "1" },
        depart: "07:10",
        depart_tz: "CET",
        arrive: "11:05",
        arrive_tz: "WET",
        duration: "4h 55m",
        seat: "14C",
        status: "cancelled",
      },
      {
        flight: "EX 1235",
        date: "2026-12-19",
        from: { code: "LIS", city: "Lisbon", terminal: "1" },
        to: { code: "OSL", city: "Oslo" },
        depart: "12:40",
        depart_tz: "WET",
        arrive: "18:35",
        arrive_tz: "CET",
        duration: "4h 55m",
        seat: "21A",
        status: "changed",
        was_depart: "12:05",
        was_arrive: "18:00",
      },
    ],
    notices: [
      {
        title: "EX 1234 is cancelled",
        text: "Choose a new flight for free or get your money back.",
        tone: "fail",
        deadline: "2026-12-10",
        options: [
          { label: "Rebook free", say: "Rebook EX 1234 for free on the next flight" },
          { label: "Refund", url: "https://example.com/refund" },
        ],
      },
      { title: "EX 1235 leaves 35 minutes later", text: "Your seat stays the same.", tone: "warn" },
    ],
  };
}

/** A flight question answered with a boarding pass and one line. Every value is invented. */
export function seedFlight(hub: FakeHub) {
  hub.say("Do I still have my flight on Saturday?", "diablo", "user");
  const reply = hub.say("Cancelled, sir. Rebooking is free until Thursday.", "diablo", "assistant", {
    steps: [{ step: "Gmail: search booking ABC123", tool: "mail" }],
    objects: [flightBlock()],
  });
  hub.trip = { flight: flightBlock(), message: reply.id, section: "diablo", leg: 0, departs: Date.parse("2026-12-12T06:10:00Z") / 1000 };
}

/** Five invented places and where he stands, as emit_object kind places sends them once the hub has cleaned them. */
export function placesBlock(): Record<string, unknown> {
  const maps = (q: string) => `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}`;
  return {
    kind: "places",
    title: "Coffee and a short walk",
    origin: { lat: 50.0875, lon: 14.4213, label: "Example Station" },
    places: [
      { name: "Example Roasters", lat: 50.0881, lon: 14.423, address: "Sample Street 4, Sometown", kind_label: "Cafe", note: "Quiet in the morning, good flat white", price: "about 60 kr", hours: "Open until 22:00", url: "https://example.com/roasters", maps_url: maps("Example Roasters Sample Street 4, Sometown"), distance_m: 140, walk_min: 2 },
      { name: "Sample Pottery Studio", lat: 50.0902, lon: 14.4181, address: "Sample Lane 9, Sometown", kind_label: "Workshop", note: "Drop in and throw a bowl, no booking", price: "about 250 kr", hours: "Open until 18:00", maps_url: maps("Sample Pottery Studio Sample Lane 9, Sometown"), distance_m: 330, walk_min: 5 },
      { name: "Riverside Garden", lat: 50.0838, lon: 14.413, kind_label: "Park", note: "A long flat loop by the water", price: "Free", maps_url: maps("50.083800,14.413000"), distance_m: 590, walk_min: 9 },
      { name: "Fictional Book Barn", lat: 50.0911, lon: 14.4262, address: "Example Square 2, Sometown", kind_label: "Bookshop", note: "Second hand, with a tea corner", price: "$$", hours: "Open until 19:00", maps_url: maps("Fictional Book Barn Example Square 2, Sometown"), distance_m: 510, walk_min: 8 },
      { name: "Imaginary Night Market", lat: 50.0795, lon: 14.4295, kind_label: "Market", note: "Street food stalls, busiest after eight", price: "about 90 kr", maps_url: maps("50.079500,14.429500"), distance_m: 1130, walk_min: 18 },
    ],
  };
}

/** A what to do question answered with the places card and one line. Every value is invented. */
export function seedPlaces(hub: FakeHub) {
  hub.say("What is there to do near the station with a friend?", "diablo", "user");
  hub.say("Five ideas within a short walk, sir.", "diablo", "assistant", { objects: [placesBlock()] });
}

/** Invented mail pushes as the hub sends them: a new mail with a deadline, a reminder that one is still unread, and a code. */
export function mailBlocks(): Record<string, unknown>[] {
  const url = "https://mail.google.com/mail/u/?authuser=you%40example.com#search/rfc822msgid%3Aone%40example.com";
  return [
    { kind: "mail", id: "mail1", from: "Alex Example", address: "alex@example.com", subject: "Draft for Friday", summary: "Wants your notes on the draft before the Friday meeting.", account: "you@example.com", url, unread: false, due: 0, due_words: "Fri 11 Dec 17:00", due_state: "later" },
    { kind: "mail", id: "mail2", from: "Sam Example", address: "sam@example.com", subject: "Lease renewal", summary: "Asks you to sign the lease renewal.", account: "you@example.com", url, unread: true, due: 0, due_words: "today 15:00", due_state: "past" },
    { kind: "mail", id: "mail3", from: "Example Service", address: "noreply@service.example", subject: "Your sign-in code", summary: "A sign-in code for Example Service.", account: "you@example.com", url, unread: false, code: "482913" },
  ];
}

/** The mail pushes, each one plain line with its mail card. Every value is invented. */
export function seedMail(hub: FakeHub) {
  for (const b of mailBlocks()) hub.say(`${b.from}: ${b.summary}`, "diablo", "assistant", { kind: "mail", pushed: true, objects: [b] });
}

/** The calendar as hub/parts/study/calendar.py sends it: an invented degree, the real plan and a what-if with an extra year. */
export function calendarBlock(): Block {
  const c = (code: string, name: string, ects: number, state: string, more: Record<string, unknown> = {}) => ({
    key: code.toLowerCase(), code, name, ects, runs: [], state, term: "", period: "", grade: "", tries: [], optional: false, unconfirmed: false, note: "", warning: "", ...more,
  });
  const term = (key: string, name: string, number: number, first: string, last: string, courses: ReturnType<typeof c>[]) => ({
    key, name, number, first, last, now: key === "2030-autumn", ects: courses.reduce((n, x) => n + x.ects, 0), courses,
  });
  const autumn = term("2030-autumn", "Autumn 2030", 3, "2030-08-01", "2031-01-31", [
    c("X200", "Kite Design", 10, "enrolled"),
    c("X210", "Lantern Lab", 5, "enrolled", { period: "january", unconfirmed: true }),
    c("X110", "Knots", 5, "planned", { tries: [{ term: "2029-autumn", period: "", grade: "00" }] }),
  ]);
  const maps = c("X300", "River Maps and Other Long Course Names", 7.5, "planned");
  const balloon = c("X310", "Balloon Engineering Project", 10, "planned");
  const loose = [c("X100", "Basket Weaving", 10, "passed", { grade: "10" }), c("X120", "Whistling", 5, "passed", { grade: "7" })];
  const owed = [c("X130", "Juggling", 5, "failed", { grade: "00" }), c("X400", "Cloud Reading", 5, "unplaced", { unconfirmed: true })];
  const optional = [c("X500", "Pottery", 5, "unplaced", { optional: true })];
  const totals = { total: 75, passed: 15, enrolled: 15, planned: 22.5, unplaced: 10, failed: 5, optional: 5, unconfirmed: 5, expected: 52.5, short: 22.5, left: 12.5 };
  const late = "X310 Balloon Engineering Project sits in Autumn 2031 but runs in spring";
  const plan = (id: number, name: string, terms: unknown[], warnings: string[]) => ({ id, name, real: id === 0, degree: "BSc Applied Whimsy", note: "", totals, warnings, terms, loose, owed, optional });
  return {
    kind: "calendar",
    title: "Calendar",
    today: "2030-10-01",
    kinds: { exam: "Exam", deadline: "Deadline", event: "Event" },
    entries: [
      { id: 1, kind: "deadline", title: "Choose electives", day: "2030-11-15", until: "", at: "", ref: "", note: "", unconfirmed: false },
      { id: 2, kind: "exam", title: "Kite Design", day: "2030-12-10", until: "", at: "09:00", ref: "x200", note: "", unconfirmed: false },
      { id: 3, kind: "event", title: "Study trip", day: "2031-03-28", until: "2031-04-03", at: "", ref: "", note: "", unconfirmed: true },
    ],
    study: {
      plans: [
        plan(0, "Real plan", [autumn, term("2031-spring", "Spring 2031", 4, "2031-02-01", "2031-07-31", [maps, balloon])], []),
        plan(2, "Extra year", [autumn, term("2031-spring", "Spring 2031", 4, "2031-02-01", "2031-07-31", [maps]), term("2031-autumn", "Autumn 2031", 5, "2031-08-01", "2032-01-31", [{ ...balloon, warning: late }]), term("2032-spring", "Spring 2032", 6, "2032-02-01", "2032-07-31", [])], [late]),
      ],
    },
  };
}

/** A made up room, drawn for the tests: no real camera picture ever goes in the repo. */
const FAKE_FRAME = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIfIiEmKzcvJik0KSEiMEExNDk7Pj4+JS5ESUM8SDc9Pjv/2wBDAQoLCw4NDhwQEBw7KCIoOzs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozv/wAARCAC0AUADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDzyilxRitCRKKXFGKAEopcUYoASilxRigBKKXFGKAEopcUYoASilxRigBKKXFGKAEopcUYoASilxRigBKKXFGKAEopcUYoASilxRigBKKXFGKAEopcUYoASilxRigBKKXFGKAEopcUYoASilxRigBKKXFGKAHYoxS4oxQAmKMUuKMUAJijFLijFACYoxS4oxQAmKMUuKMUAJijFLijFACYoxS4oxQAmKMUuKMUAJijFLijFACYoxS4oxQAmKMUuKMUAJijFLijFACYoxS4oxQAmKMUuKMUAJijFLijFACYoxS4oxQAmKMUuKMUAJijFLijFACYoxS4oxQAmKMUuKMUAOxRilooATFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFGKWigBcUYp2KMUxjcUYp2KMUANxRinYoxQA3FGKdijFADcUYp2KMUANxRinYoxQA3FGKdijFADcUYp2KMUANxRinYoxQA3FGKdijFADcUYp2KMUANxRinYoxQA3FGKditH+yP8Apv8A+Of/AF6iU4x3KUW9jMxRitP+yP8Apv8A+Of/AF6P7I/6b/8Ajn/16n2sO4/ZyMzFGK0/7I/6b/8Ajn/16P7I/wCm/wD45/8AXo9rDuHs5GZijFaf9kf9N/8Axz/69H9kf9N//HP/AK9HtYdw9nIzMUYq7dWP2aIP5m7LYxtxVTFXGSkrolprRjcUYp2KMVQhuKMU7FGKAG4oxTsUYoAXFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFGKWigBMUYpaKAExRilooATFKqM7hEUszHAAGSTSqjO4RFLMxwABkk13Oj6PFpcOTh7hx87/0Ht/P+UTmooqMeY5WPQNUljDrZsAf7zBT+ROaqXNnc2j7biB4jkgblwDjrg9/wr0eo54IrmFoZkDxuMMp71iqz6o09mjzbFGK0dY0ttLu/LDF4nG6NiO3ofcf4Vn10J3V0ZNWExXRVz1dDXPiOhtS6hRRRXKbBRRRQAUUUUAUtU/49l/3x/I1lYrV1P/j2X/fH8jWXXbR+A5qnxCYoxS0VsZiYoxS0UAJijFLRQA7FGKXFGKAExRilxRigBMUYpcUYoATFGKXFGKAExRilxRigBMUYpcUYoATFGKXFGKAExRilxRigBMUYpcUYoAv6DEkutWyuMgMW/EAkfqK7qvPLS4a0u4rhc5jYNgHGR3GffpXfwzR3EKzQuHjcZDCuastUzam9CSiiisTUwfFsaGwhlI+dZdoPsQc/yFcnit/xRfJPcR2sT7lhyXweN3p9R/U1g4rrppqJzz3ExW/WDit6ssR0NKXUKKKK5TYKKKKACiiigCnqX/Huv++P5GszFamo/wDHuv8Av/0NZmK7aPwHNU+ITFGKXFGK2MxMUYpcUYoATFGKXFGKAHYoxS4oxQAmKMUuKMUAJijFLil2H0pNpbjSbG4oxTth9KNh9KXNHuPlY3FGKdsPpRsPpRzR7hysbijFO2H0o2H0o5o9w5WNxRinbD6UbD6Uc0e4crG4oxTth9KNh9KOaPcOVjcUYp2w+lBUjqKfMu4rMYTirumazcaYxEYDxMctGx4+o9DVJ+1MoaT0YJ2Om/4TD/pw/wDI3/2NV7zxVcTwmOCEW+4YL79zfhwMVg0VCpxXQrnkODc9KdimDqKkxWhAmK3KxMVt1zYjob0uoUUUVymwUUUUAFFFFAFTUf8Aj3X/AHv6Gs7FaWof6hf97+hrOxXbR+A5qnxCYoxS4oxWxmJijFLijFACYoxS4oxQAtFOxRimMbRTsUYoAbUtMxT6563Q0p9QooorA1CiiigAooooAKKKKACiiigApr9KdSN0q4fEiZbEEnamVJL2qOuo5wooooAVfvD61LUS/eH1qfFNDG1tVj4rYrmxHQ2pdQooorlNgooooAKKKKAKt/8A6hf97+hrPrRvv9SP97+hqhiu6j8Bz1PiG0U7FGK2MxtFOxRigBtFOxRigB2KMUuKMUAJijFLijFACYpaMUVz1uhpT6hRRRWBqFFFFABRRRQAUUUUAFFFFABSGloq4fEiZbEM3aoqmn/hqGuo5wooooAcv3x9asYqun31+tWcU0MTFa1ZWK1a5sR0NqXUKKKK5TYKKKKACiiigCte/wCpH+9VLFXrz/Uj/eqliu6j8Bz1PiExRilxRitjMTFGKXFGKAExRilxRigBcUYp1FAxuKMU6igBuKTFPorOcOYcZWGYoxT6Kj2K7lc7GYoxT6KPYruHOxmKMU+ij2K7hzsZijFPoo9iu4c7GYoxT6KPYruHOxmKUCnUU1SSdwc7ognUnbgE/Sotj/3T+VXKK1M7FPY/90/lRsf+6fyq5RRYLFREbevynr6VZxTqKAG4rR82P++v51QorOdNTLjLlL/mx/31/OjzY/76/nVCis/q67l+0Zf82P8Avr+dHmx/31/OqFFH1ddw9oy/5sf99fzo82P++v51Qoo+rruHtGWbp1aIBWBO7saqYp1FbQjyqxnJ3dxuKMU6irENxRinUUANxRinUUALRS4oxQAlFLijFACUUuKMUAJRS4oxQAlFLijFACUUuKMUAJRS4oxQAlFLijFACUUuKMUAJRS4oxQAlFLijFACUUuKMUAJRS4oxQAlFLijFACUUuKMUAJRS4oxQAlFLijFACUUuKMUAJRS4oxQAlFLijFAC0UUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAH/9k=";

const FAKE_POSE = [
  [0.52, 0.45, 0.9], [0.53, 0.43, 0.9], [0.51, 0.43, 0.9], [0.54, 0.44, 0.9], [0.5, 0.44, 0.9],
  [0.56, 0.56, 0.9], [0.48, 0.56, 0.9], [0.58, 0.66, 0.9], [0.46, 0.66, 0.9], [0.57, 0.75, 0.9], [0.47, 0.75, 0.9],
  [0.55, 0.76, 0.9], [0.49, 0.76, 0.9], [0.56, 0.82, 0.5], [0.5, 0.82, 0.5], [0.56, 0.84, 0.2], [0.5, 0.84, 0.2],
];

