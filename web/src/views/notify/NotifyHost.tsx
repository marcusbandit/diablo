import { useCallback, useEffect, useRef, useState } from "react";
import { useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { WORDS } from "../../lib/words";
import { alertFor, type Alert } from "./alerts";
import { looking } from "./reading";
import { notifyChoice, systemAlerts, useNotifications } from "./store";

const W = WORDS.notifications;

/**
 * Tells him about a message he is not looking at: in the page while he is on another part of it, and
 * through the browser while he is elsewhere. Where the browser refuses, it waits for him in the page.
 */
export function NotifyHost({ room, title, open }: { room: string | null; title: string; open: (section: string, at: number) => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const { set } = useNotifications();
  const [missed, setMissed] = useState<Alert[]>([]);
  const waiting = useRef(missed);
  waiting.current = missed;
  const here = useRef(room);
  here.current = room;
  const go = useRef(open);
  go.current = open;
  const shown = useRef(new Map<number, { alert: Alert; note: Notification }>());

  const inPage = useCallback(
    (a: Alert) => toast(a.body ? `${a.title}: ${a.body}` : a.title, "ok", { label: W.open, run: () => go.current(a.section, a.id) }),
    [toast],
  );

  const tell = useCallback(
    (a: Alert) => {
      if (looking()) {
        if (notifyChoice() && here.current !== a.section) inPage(a);
        return;
      }
      if (notifyChoice() === false) return;
      setMissed((all) => [...all.filter((x) => x.id !== a.id), a]);
      if (!notifyChoice() || !systemAlerts()) return;
      // The tag keeps two open tabs from saying the same thing twice.
      const note = new Notification(a.title, { body: a.body, tag: `diablo-${a.id}`, icon: "/app/apple-touch-icon.png" });
      shown.current.set(a.id, { alert: a, note });
      note.onclick = () => {
        window.focus();
        go.current(a.section, a.id);
        note.close();
      };
    },
    [inPage],
  );

  useHubEvents((e) => {
    if (e.kind === "message" && typeof e.section === "string" && typeof e.id === "number") {
      const { section, id } = e as { section: string; id: number };
      if (notifyChoice() === false || (looking() && here.current === section)) return;
      hub.messages(section, { after: id - 1, limit: 1 }).then(
        ([message]) => {
          const alert = message?.id === id ? alertFor(message, section) : null;
          if (alert) tell(alert);
        },
        () => {},
      );
    } else if (e.kind === "read" && typeof e.id === "number") {
      // Read here or on another device: nothing left to tell.
      const read = (a: Alert) => a.section === e.section && a.id <= (e.id as number);
      setMissed((all) => (all.some(read) ? all.filter((a) => !read(a)) : all));
      for (const [id, { alert, note }] of shown.current) {
        if (!read(alert)) continue;
        note.close();
        shown.current.delete(id);
      }
    }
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
