import type { Hub, Message } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { useHub, useHubEvents } from "../../lib/hub";
import { firstNew } from "./alerts";

type Marks = Record<string, number>;

/** He has the page in front of him. */
export const looking = () => document.visibilityState === "visible" && document.hasFocus();

const STARTS = "diablo.read.starts";

/**
 * Where a room stood when this browser first saw it, for the rooms in `newest`. A room nobody has read has
 * no mark on the hub, and starts out as read, or every one of them would be new at first. Kept, so what
 * comes later is still new after a reload.
 */
export function startsFor(newest: Marks, store: Pick<Storage, "getItem" | "setItem"> = localStorage): Marks {
  let kept: Marks = {};
  try {
    kept = JSON.parse(store.getItem(STARTS) ?? "{}") ?? {};
  } catch {
    // blocked or broken: they start here
  }
  const starts = { ...newest, ...kept };
  try {
    store.setItem(STARTS, JSON.stringify(starts));
  } catch {
    // blocked: they start again on the next visit
  }
  return starts;
}

const ahead = (have: Marks, section: string, id: number): Marks => (id > (have[section] ?? -1) ? { ...have, [section]: id } : have);

const LINES = 50;
const lines = new Map<number, Promise<Message | null>>();

/** The message an event names, read once for everyone who asks. The event does not say whose it is. */
export function lineOf(hub: Hub, section: string, id: number): Promise<Message | null> {
  const known = lines.get(id);
  if (known) return known;
  const asked = hub.messages(section, { after: id - 1, limit: 1 }).then(
    ([message]) => (message?.id === id ? message : null),
    () => {
      lines.delete(id);
      return null;
    },
  );
  lines.set(id, asked);
  if (lines.size > LINES) lines.delete(lines.keys().next().value!);
  return asked;
}

/** How far he has read in every room, on any device, and which rooms hold something newer. */
export function useReadMarks(rooms: string[]) {
  const { hub, link } = useHub();
  const [marks, setMarks] = useState<Marks | null>(null);
  const [newest, setNewest] = useState<Marks>({});
  const names = rooms.join("\n");
  /** What the hub did not take: a standby refuses the write, and the connection may be gone. */
  const unsent = useRef<Marks>({});
  const post = useCallback(
    (section: string, id: number) => {
      hub.markRead(section, id).catch(() => {
        unsent.current = ahead(unsent.current, section, id);
      });
    },
    [hub],
  );

  useEffect(() => {
    if (link !== "live") return;
    const again = Object.entries(unsent.current);
    unsent.current = {};
    for (const [section, id] of again) post(section, id);
  }, [link, post]);

  useEffect(() => {
    if (link !== "live" || !names) return;
    let gone = false;
    const ids = names.split("\n");
    Promise.all([
      hub.readMarks(),
      Promise.all(ids.map((id) => hub.messages(id, { limit: 1 }).then(([last]) => last ?? null, () => undefined))),
    ]).then(
      ([read, last]) => {
        if (gone) return;
        // A room that could not be read has no start yet, rather than a wrong one.
        const starts = startsFor(Object.fromEntries(ids.flatMap((id, i) => (last[i] === undefined ? [] : [[id, last[i]?.id ?? 0]]))));
        setMarks((have) => Object.entries({ ...starts, ...read }).reduce((all, [id, at]) => ahead(all, id, at), have ?? {}));
        setNewest((have) => ids.reduce((all, id, i) => (last[i] && last[i].role !== "user" ? ahead(all, id, last[i].id) : all), have));
      },
      () => {},
    );
    return () => {
      gone = true;
    };
  }, [hub, link, names]);

  useHubEvents((e) => {
    const { section, id } = e as Record<string, unknown>;
    if (typeof section !== "string" || typeof id !== "number") return;
    // His own lines are nothing new to him.
    if (e.kind === "message") lineOf(hub, section, id).then((m) => m && m.role !== "user" && setNewest((have) => ahead(have, section, id)));
    else if (e.kind === "read") setMarks((have) => have && ahead(have, section, id));
  });

  /** Posts it too, so the phone knows. */
  const read = useCallback(
    (section: string, id: number) => {
      setMarks((have) => ahead(have ?? {}, section, id));
      post(section, id);
    },
    [post],
  );

  const unread = (section: string) => marks?.[section] != null && (newest[section] ?? 0) > marks[section];
  return { marks, unread, read };
}

/**
 * Marks a room read once he has really seen its last line: the page in front of him and the
 * conversation at its end. Gives the message the "New" line goes above, for what came in while he
 * was not there.
 */
export function useReading(
  stream: React.RefObject<HTMLDivElement | null>,
  { messages, newer, mark, onRead }: { messages: Message[]; newer: boolean; mark: number | null; onRead: (id: number) => void },
) {
  const [line, setLine] = useState<number | null>(null);
  const last = messages.length ? messages[messages.length - 1].id : 0;
  const seen = useRef<number | null>(null);
  const now = useRef({ last, newer, onRead });
  now.current = { last, newer, onRead };

  const atEnd = useCallback(() => {
    const el = stream.current;
    return !!el && looking() && !now.current.newer && el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  }, [stream]);

  // Where he was when he opened the room; what is past it is new to him. This view's own reading moves
  // `seen` first, so a mark ahead of it was read somewhere else, and that is no longer new here either.
  useEffect(() => {
    if (mark == null || !last || (seen.current != null && mark <= seen.current)) return;
    seen.current = mark;
    setLine(mark);
  }, [mark, last]);

  useEffect(() => {
    if (seen.current == null) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const check = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const { last, onRead } = now.current;
        if (seen.current == null || last <= seen.current || !atEnd()) return;
        seen.current = last;
        onRead(last);
      }, 700);
    };
    // Leaving after he read everything starts the line afresh.
    const left = () => seen.current != null && seen.current >= now.current.last && setLine(seen.current);
    check();
    const el = stream.current;
    el?.addEventListener("scroll", check, { passive: true });
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("blur", left);
    return () => {
      clearTimeout(timer);
      el?.removeEventListener("scroll", check);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("blur", left);
    };
  }, [stream, atEnd, last, newer, mark]);

  // What arrives while he watches is not new to him, unless a line already stands above it.
  const latest = useRef(0);
  useEffect(() => {
    const before = latest.current;
    if (last <= before) return;
    latest.current = last;
    if (before && atEnd()) setLine((have) => (have != null && firstNew(messages.filter((m) => m.id <= before), have) != null ? have : last));
  }, [last]);

  const clear = useCallback(() => setLine(now.current.last), []);
  return { newFrom: firstNew(messages, line), clear };
}
