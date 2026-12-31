import { useEffect, useMemo, useState, useSyncExternalStore } from "react";

import { type Cut, Cuts, type Detail, hasJapanese, Popup, readDetail, untaught } from "./lookup";
import { engine, useEngine } from "./useEngine";

export const cuts = new Cuts((texts) => engine.japaneseWords(texts));
export const popup = new Popup();

const SETTLE_MS = 300;
const version = () => cuts.version;

/** The words of several texts, as the hub cut them, each null until they are known or when there is no Japanese in it. */
const none = () => () => undefined;
const zero = () => 0;

export function useCutsOf(texts: string[]): (Cut[] | null)[] {
  const japanese = texts.some((t) => t && hasJapanese(t));
  const seen = useSyncExternalStore(japanese ? cuts.subscribe : none, japanese ? version : zero, japanese ? version : zero);
  const key = texts.join("\u0000");
  useEffect(() => {
    const wanted = texts.filter((t) => t && hasJapanese(t) && !cuts.get(t));
    if (!wanted.length) return;
    const wait = setTimeout(() => wanted.forEach((t) => cuts.want(t)), SETTLE_MS);
    return () => clearTimeout(wait);
  }, [key]);
  return useMemo(
    () => texts.map((t) => (t && hasJapanese(t) ? (cuts.get(t) ?? null) : null)).map((c) => (c?.length ? c : null)),
    [key, seen],
  );
}

export function useCuts(text: string): Cut[] | null {
  const list = useMemo(() => [text], [text]);
  return useCutsOf(list)[0];
}

export const useOpened = () => useSyncExternalStore(popup.subscribe, popup.get, popup.get);

export type Looked = { status: "loading" | "ready" | "failed"; detail: Detail };

const known = new Map<string, Detail>();
const asking = new Map<string, Promise<Detail | null>>();
const MAX_DETAILS = 200;
engine.whenWiped(() => {
  known.clear();
  asking.clear();
});

const keyOf = (c: Cut) => `${c.surface}\u0000${c.reading}\u0000${c.lemma}`;

/** Asks the hub for a word as practice stands at tick. Its examples hold back what would answer the open question, so they are asked
 * for each time and never kept. */
function lookUp(cut: Cut, tick: number): Promise<Detail | null> {
  const key = `${keyOf(cut)}\u0000${tick}`;
  const going = asking.get(key);
  if (going) return going;
  const call: Promise<Detail | null> = engine
    .japaneseWord(cut.surface, cut.reading, cut.lemma)
    .then((raw) => {
      if (!raw) return null;
      const detail = readDetail(raw, cut);
      known.set(keyOf(cut), untaught(detail));
      for (const old of known.keys()) {
        if (known.size <= MAX_DETAILS) break;
        known.delete(old);
      }
      return detail;
    })
    .finally(() => asking.get(key) === call && asking.delete(key));
  asking.set(key, call);
  return call;
}

/** Keeps what is now known of a word, such as its standing once it was added to practice, for every card that opens it. */
export function remember(cut: Cut, detail: Detail) {
  known.set(keyOf(cut), untaught(detail));
  changed.forEach((fn) => fn(keyOf(cut), detail));
}
const changed = new Set<(key: string, detail: Detail) => void>();

/** What the hub knows of a word: loading, then its reading, pitch and meaning. A word the hub cannot be asked about still has what the text gave it. */
export function useDetail(cut: Cut): Looked {
  const tick = useEngine((s) => s.practiceTick);
  const bare: Detail = { surface: cut.surface, reading: cut.reading, lemma: cut.lemma, meaning: null, pitch: null };
  const [got, setGot] = useState<Looked>(() => {
    const have = known.get(keyOf(cut));
    return have ? { status: "ready", detail: have } : { status: "loading", detail: bare };
  });
  useEffect(() => {
    const mine = keyOf(cut);
    const follow = (key: string, detail: Detail) => key === mine && setGot({ status: "ready", detail });
    changed.add(follow);
    return () => void changed.delete(follow);
  }, [cut.surface, cut.reading, cut.lemma]);
  useEffect(() => {
    let live = true;
    const failed = () => live && setGot((now) => (now.status === "ready" ? now : { status: "failed", detail: bare }));
    setGot((now) => (now.detail.taught ? { ...now, detail: untaught(now.detail) } : now));
    void lookUp(cut, tick)
      .then((d) => (d ? live && setGot({ status: "ready", detail: d }) : failed()))
      .catch(failed);
    return () => {
      live = false;
    };
  }, [cut.surface, cut.reading, cut.lemma, tick]);
  return got;
}
