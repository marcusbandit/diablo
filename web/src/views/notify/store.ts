import { useCallback, useSyncExternalStore } from "react";
import { useToast } from "../../lib/toast";
import { WORDS } from "../../lib/words";

const W = WORDS.notifications;
const KEY = "diablo.notifications";
const listeners = new Set<() => void>();

const choiceIn = (saved: string | null) => (saved === "on" ? true : saved === "off" ? false : null);

/** What he chose in this browser; null until he has. */
let chosen: boolean | null = null;
try {
  chosen = choiceIn(localStorage.getItem(KEY));
} catch {
  // private windows may refuse storage; the choice then lasts as long as the page
}

export const notifyChoice = () => chosen;

// Switched in another tab: it holds for this one too.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key !== KEY) return;
    chosen = choiceIn(e.newValue);
    for (const l of listeners) l();
  });
}

function choose(on: boolean): void {
  chosen = on;
  try {
    localStorage.setItem(KEY, on ? "on" : "off");
  } catch {
    // see above
  }
  for (const l of listeners) l();
}

/** Whether the browser itself can show one. Chrome refuses on plain http, so alerts then stay in the page. */
export const systemAlerts = () => works && window.isSecureContext && "Notification" in window && Notification.permission === "granted";

/** Chrome on Android grants the permission and then throws: it only shows those of a service worker. */
let works = true;

/** Shows one through the browser, or null where it cannot. */
export function raise(title: string, options: NotificationOptions): Notification | null {
  if (!systemAlerts()) return null;
  try {
    return new Notification(title, options);
  } catch {
    works = false;
    return null;
  }
}

export function useNotifications() {
  const toast = useToast();
  const on = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => chosen === true,
  );
  const set = useCallback(
    async (next: boolean) => {
      if (!next) return choose(false);
      if (!window.isSecureContext || !("Notification" in window)) {
        choose(true);
        return toast(W.insecure);
      }
      const answer = await Notification.requestPermission();
      if (answer === "granted") choose(true);
      else if (answer === "denied") toast(W.blocked, "fail");
    },
    [toast],
  );
  return { on, set };
}
