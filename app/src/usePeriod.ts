import { useCallback, useEffect, useRef, useState } from "react";

import { addDays, dayNow, holds, localDay, periodTitle, type Range, rangeOf, type Span, startsLog, step, type View } from "./periods";

import { alike } from "./same";
import { engine } from "./useEngine";

export { localDay, type View };
type Place = { span: Span; day: string | null };

export type Period = {
  span: Span;
  day: string;
  range: Range;
  title: string;
  choose: (span: Span) => void;
  back: (() => void) | null;
  next: (() => void) | null;
  /** Opens one day from a chart; `undo` then leads back to where he was. */
  open: (day: string) => void;
  openWeek: (day: string) => void;
  home: () => void;
  /** Steps back out of what he opened. False when there is nothing to step out of. */
  undo: () => boolean;
};

/**
 * Which day, week or month is on screen. A day of null follows today, so the page rolls over with it.
 * `first` is the first day with anything logged, null with nothing at all and undefined until it is known.
 * With `rolling` a week is the seven days up to today, so it is never empty on a Monday.
 */
export function usePeriod(start: Span, today: string, first: string | null | undefined, rolling = false): Period {
  const ending = rolling ? today : undefined;
  const [at, setAt] = useState<Place>({ span: start, day: null });
  const [trail, setTrail] = useState<Place[]>([]);
  const day = at.day !== null && at.day < today ? at.day : today;
  const range = rangeOf(at.span, day, ending);
  const current = holds(range, today);
  const go = (place: Place) => setAt({ span: place.span, day: place.day !== null && holds(rangeOf(place.span, place.day, ending), today) ? null : place.day });
  const into = (place: Place) => {
    setTrail((t) => [...t, at]);
    go(place);
  };
  return {
    span: at.span,
    day,
    range,
    title: periodTitle(at.span, day, today, ending),
    choose: (span) => {
      setTrail([]);
      go({ span, day: at.day });
    },
    back: startsLog(range, first) ? null : () => go({ span: at.span, day: step(at.span, day, -1, ending) }),
    next: current ? null : () => go({ span: at.span, day: step(at.span, day, 1, ending) }),
    open: (d) => into({ span: "day", day: d }),
    openWeek: (d) => into({ span: "week", day: d }),
    home: () => {
      setTrail([]);
      setAt({ span: start, day: null });
    },
    undo: () => {
      const last = trail[trail.length - 1];
      if (last) {
        setTrail((t) => t.slice(0, -1));
        setAt(last);
        return true;
      }
      if (at.span === start && at.day === null) return false;
      setAt({ span: start, day: null });
      return true;
    },
  };
}

/**
 * The history for a period, the last one held on screen until the next is in, so a step never blinks.
 * `view` is the period the held data belongs to, and `fresh` the last answer the hub gave this page. `reload` reads the period on screen when it
 * runs, also when it was asked for before he stepped to another one.
 */
export function useHeld<T>(view: View, read: (view: View) => Promise<T | null>, again: unknown, recall: (view: View) => { view: View; data: T } | null): { view: View; data: T | null; fresh: T | null; stale: boolean; failed: boolean; reload: () => Promise<void> } {
  const [held, setHeld] = useState<{ view: View; data: T } | null>(() => recall(view));
  const [fresh, setFresh] = useState<T | null>(null);
  const [failed, setFailed] = useState(false);
  const turn = useRef(0);
  const reader = useRef(read);
  reader.current = read;
  const last = useRef(recall);
  last.current = recall;
  const { span, day } = view;
  const wanted = useRef(view);
  wanted.current = view;
  const reload = useCallback(async () => {
    const mine = ++turn.current;
    const asked = wanted.current;
    const kept = last.current(asked);
    if (kept) setHeld((now) => (now && alike(now.view, asked) ? now : kept));
    const data = await reader.current(asked).catch(() => null);
    if (mine !== turn.current) return;
    setFailed(data === null);
    if (data === null) return;
    setFresh(data);
    setHeld({ view: asked, data });
  }, []);
  useEffect(() => void reload(), [reload, span, day, again]);
  useEffect(() => engine.rooms.whenOpen(() => setHeld((now) => now ?? last.current(wanted.current))), []);
  useEffect(
    () =>
      engine.whenWiped(() => {
        turn.current += 1;
        setHeld(null);
        setFresh(null);
      }),
    [],
  );
  const same = held !== null && held.view.span === span && held.view.day === day;
  return { view: held?.view ?? view, data: held && (same || !failed) ? held.data : null, fresh, stale: held !== null && !same, failed, reload };
}

/** Which day a log is on and where it begins, as the hub last said it for a day that has not ended here. */
export function useLogDay(roll: number) {
  const local = localDay(roll);
  const [known, setKnown] = useState<{ today: string; first: string | null | undefined; heard: string }>({ today: local, first: undefined, heard: local });
  const hear = useCallback(
    ({ today, first }: { today: string; first: string | null }) => {
      const heard = localDay(roll);
      setKnown((cur) => (cur.today === today && cur.first === first && cur.heard === heard ? cur : { today, first, heard }));
    },
    [roll],
  );
  return { today: dayNow(known, local), first: known.first, hear };
}

export const before = (range: Range, span: Span): Range => rangeOf(span, addDays(range.since, -1));
