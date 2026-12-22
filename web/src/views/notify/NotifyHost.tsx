import { useCallback, useEffect, useRef, useState } from "react";
import type { Section } from "@diablo/hub";
import { bringUp } from "../../lib/desktop";
import { useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { WORDS } from "../../lib/words";
import { alertFor, type Alert } from "./alerts";
import { lineOf, looking } from "./reading";
import { notifyChoice, raise, systemAlerts, useNotifications } from "./store";

const W = WORDS.notifications;

/** A reply he watches come in, in another tab, is marked read about 700 ms later. */
const SETTLE_MS = 1300;
/** How many replies from while the connection was gone are called out one by one. */
const CAUGHT_UP = 3;

/**
 * Tells him about a message he is not looking at: in the page while he is on another part of it, and
 * through the browser while he is elsewhere. Where the browser refuses, it waits for him in the page.
 */
export function NotifyHost({ rooms, room, title, open }: { rooms: Section[]; room: string | null; title: string; open: (section: string, at: number) => void }) {
  const { hub, link } = useHub();
  const toast = useToast();
  const { set } = useNotifications();
  const [missed, setMissed] = useState<Alert[]>([]);
  const waiting = useRef(missed);
  waiting.current = missed;
  const here = useRef(room);
  here.current = room;
  const go = useRef(open);
  go.current = open;
  const all = useRef(rooms);
  all.current = rooms;
  const shown = useRef(new Map<number, { alert: Alert; note: Notification }>());
  const told = useRef(new Set<number>());
  const readTo = useRef<Record<string, number>>({});
  /** The newest message this page knows of, 0 until the hub has said. */
  const newest = useRef(0);

  const inPage = useCallback(
    (a: Alert) => toast(a.body ? `${a.title}: ${a.body}` : a.title, "ok", { label: W.open, run: () => go.current(a.section, a.id) }),
    [toast],
  );

  const tell = useCallback(
    (a: Alert) => {
      if (told.current.has(a.id) || a.id <= (readTo.current[a.section] ?? 0)) return;
      told.current.add(a.id);
      if (looking()) {
        if (notifyChoice() && here.current !== a.section) inPage(a);
        return;
      }
      if (notifyChoice() === false) return;
      setMissed((all) => [...all.filter((x) => x.id !== a.id), a]);
      if (!notifyChoice()) return;
      // The tag keeps two open tabs from saying the same thing twice.
      const note = raise(a.title, { body: a.body, tag: `diablo-${a.id}`, icon: "/app/apple-touch-icon.png" });
      if (!note) return;
      shown.current.set(a.id, { alert: a, note });
      note.onclick = () => {
        bringUp();
        go.current(a.section, a.id);
        note.close();
      };
    },
    [inPage],
  );

  /** Read here or on another device: nothing left to tell. */
  const covered = useCallback((section: string, upTo: number) => {
    readTo.current[section] = Math.max(upTo, readTo.current[section] ?? 0);
    const read = (a: Alert) => a.section === section && a.id <= upTo;
    setMissed((all) => (all.some(read) ? all.filter((a) => !read(a)) : all));
    for (const [id, { alert, note }] of shown.current) {
      if (!read(alert)) continue;
      note.close();
      shown.current.delete(id);
    }
  }, []);

  // The hub does not repeat what happened while the connection was gone, so it is read then.
  useEffect(() => {
    if (link !== "live") return;
    const from = newest.current;
    if (!from) {
      hub.history({ limit: 1 }).then((page) => (newest.current = Math.max(newest.current, page.messages.at(-1)?.id ?? 0)), () => {});
      return;
    }
    Promise.all([
      hub.readMarks(),
      Promise.all(all.current.map((s) => hub.messages(s.id, { after: from, limit: 20 }).then((rows) => rows.map((m) => ({ m, section: s.id })), () => []))),
    ]).then(
      ([read, found]) => {
        for (const [section, id] of Object.entries(read)) covered(section, id);
        const late = found.flat().sort((a, b) => a.m.id - b.m.id);
        newest.current = Math.max(newest.current, late.at(-1)?.m.id ?? 0);
        const alerts = late.flatMap(({ m, section }) => (m.meta?.superseded_by == null ? (alertFor(m, section) ?? []) : []));
        for (const a of alerts.slice(-CAUGHT_UP)) tell(a);
      },
      () => {},
    );
  }, [hub, link, covered, tell]);

  useHubEvents((e) => {
    if (e.kind === "message" && typeof e.section === "string" && typeof e.id === "number") {
      const { section, id } = e as { section: string; id: number };
      const known = () => (newest.current = Math.max(newest.current, id));
      if (notifyChoice() === false || (looking() && here.current === section)) return void known();
      const wait = looking() ? 0 : SETTLE_MS;
      lineOf(hub, section, id).then((message) => {
        if (!message) return;
        known();
        const alert = alertFor(message, section);
        if (alert) setTimeout(() => tell(alert), wait);
      });
    } else if (e.kind === "read" && typeof e.section === "string" && typeof e.id === "number") covered(e.section, e.id);
  });

  useEffect(() => {
    const back = () => {
      if (!looking() || !waiting.current.length) return;
      const away = waiting.current.filter((a) => a.section !== here.current);
      const last = waiting.current[waiting.current.length - 1];
      setMissed([]);
      for (const { note } of shown.current.values()) note.close();
      shown.current.clear();
      if (notifyChoice() == null) toast(last.title, "ok", { label: W.turn_on, run: () => void set(true) });
      else if (!systemAlerts()) for (const a of away.slice(-3)) inPage(a);
    };
    window.addEventListener("focus", back);
    document.addEventListener("visibilitychange", back);
    return () => {
      window.removeEventListener("focus", back);
      document.removeEventListener("visibilitychange", back);
    };
  }, [inPage, set, toast]);

  const count = notifyChoice() ? missed.length : 0;
  useEffect(() => {
    const name = title === "Diablo" ? "Diablo" : `${title}, Diablo`;
    document.title = count ? `(${count}) ${name}` : name;
  }, [count, title]);

  return null;
}
