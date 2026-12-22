import type { Talk, TalkLine } from "./engine/wire";
import type { TalkHead } from "./engine/talks";
import { S } from "./strings";

export const LINE_CHARS = 400;

export type Said = { key: string; who: TalkLine["who"]; name: string; text: string; now: boolean };

export function called(talk: Pick<TalkHead, "kind" | "title" | "began">): string {
  const words = talk.began ? S.talking.with : S.talking.before;
  return (words[talk.kind] ?? words.call)(talk.title);
}

export type Stage = "waiting" | "on" | "over";

export const stageOf = (talk: Pick<Talk, "live" | "began">): Stage => (!talk.live ? "over" : talk.began ? "on" : "waiting");

export const ended = (talk: Pick<TalkHead, "kind" | "title">): string => (S.talking.over[talk.kind] ?? S.talking.over.call)(talk.title);

export const endWord = (kind: string): string => S.talking.end[kind] ?? S.talking.end.call;

function nameOf(line: Pick<TalkLine, "who" | "name">, talk: Pick<Talk, "kind" | "title">): string {
  if (line.who === "he") return S.persona.name.diablo;
  if (line.who === "owner") return S.talking.you;
  return line.name || (talk.kind === "meeting" ? S.talking.someone : talk.title || S.talking.they);
}

export function newestFirst(talk: Pick<Talk, "kind" | "title" | "lines" | "now">): Said[] {
  const { now } = talk;
  const all: (Omit<TalkLine, "id" | "at"> & { key: string })[] = talk.lines.map((line) => ({ key: String(line.id), who: line.who, name: line.name, text: line.text }));
  if (now.who && now.text) all.push({ key: "now", who: now.who, name: now.name ?? "", text: now.text });
  let before = "";
  return all
    .map((line) => {
      const name = line.who === "note" ? "" : nameOf(line, talk);
      const by = `${line.who}:${name}`;
      const head = by === before ? "" : name;
      before = by;
      return { key: line.key, who: line.who, name: head, text: line.text, now: line.key === "now" };
    })
    .reverse();
}

const two = (n: number) => String(n).padStart(2, "0");

export function lasted(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}
