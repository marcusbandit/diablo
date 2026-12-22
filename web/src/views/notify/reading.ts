import type { Message } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { useHub, useHubEvents } from "../../lib/hub";
import { firstNew } from "./alerts";

type Marks = Record<string, number>;

/** He has the page in front of him. */
export const looking = () => document.visibilityState === "visible" && document.hasFocus();

const STARTS = "diablo.read.starts";

/**
 * Where a room stood when this browser first saw it. A room nobody has read has no mark on the hub, and
 * starts out as read, or every one of them would be new at first. Kept, so what comes later is still new
 * after a reload.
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

const ahead = (have: Marks, section: string, id: number): Marks => (id > (have[section] ?? 0) ? { ...have, [section]: id } : have);

/** How far he has read in every room, on any device, and which rooms hold something newer. */
export function useReadMarks(rooms: string[]) {
  const { hub, link } = useHub();
  const [marks, setMarks] = useState<Marks | null>(null);
  const [newest, setNewest] = useState<Marks>({});
  const names = rooms.join("\n");

  useEffect(() => {
    if (link !== "live" || !names) return;
    let gone = false;
    const ids = names.split("\n");
    Promise.all([
      hub.readMarks(),
      Promise.all(ids.map((id) => hub.messages(id, { limit: 1 }).then(([last]) => (last && last.role !== "user" ? last.id : 0), () => 0))),
    ]).then(
      ([read, last]) => {
        if (gone) return;
        const starts = startsFor(Object.fromEntries(ids.map((id, i) => [id, last[i]])));
        setMarks((have) => ids.reduce((all, id) => ahead(all, id, read[id] ?? starts[id]), have ?? {}));
        setNewest((have) => ids.reduce((all, id, i) => ahead(all, id, last[i]), have));
      },
      () => !gone && setMarks((have) => have ?? {}),
    );
    return () => {
      gone = true;
    };
  }, [hub, link, names]);

  useHubEvents((e) => {
    const { section, id } = e as Record<string, unknown>;
    if (typeof section !== "string" || typeof id !== "number") return;
    if (e.kind === "message") setNewest((have) => ahead(have, section, id));
    else if (e.kind === "read") setMarks((have) => have && ahead(have, section, id));
  });

  /** Posts it too, so the phone knows. A standby refuses the write; the next line he reads carries it. */
  const read = useCallback(
    (section: string, id: number) => {
      setMarks((have) => ahead(have ?? {}, section, id));
      hub.markRead(section, id).catch(() => {});
    },
    [hub],
  );

  const unread = (section: string) => !!marks && (newest[section] ?? 0) > (marks[section] ?? 0);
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

  // Where he was when he opened the room; what is past it is new to him.
  useEffect(() => {
    if (seen.current != null || mark == null || !last) return;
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
