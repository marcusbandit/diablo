import { HubError, type Hub, type HubEvent } from "@diablo/hub";

export type Link = "connecting" | "live" | "down";

const PING_S = 30;

export type Waits = { again: number; down: number; silent: number };

/** Milliseconds before the next try after a stream that ended and after a hub that did not answer, and how long a
 * stream may say nothing before it counts as gone: two of the hub's keepalives and a little. */
export const WAITS: Waits = { again: 3000, down: 5000, silent: (PING_S * 2 + 10) * 1000 };

/** Follows the hub's events until the returned function is called, over a new stream whenever one ends. */
export function follow(
  hub: Pick<Hub, "events" | "whoami">,
  on: { event: (event: HubEvent) => void; link: (link: Link) => void; revoked: () => void },
  waits: Waits = WAITS,
): () => void {
  let stopped = false;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let quiet: ReturnType<typeof setTimeout> | undefined;
  let stream: AbortController | null = null;

  const tell = (event: HubEvent) => {
    if (stopped) return;
    try {
      on.event(event);
    } catch (err) {
      console.error(err);
    }
  };

  const open = async () => {
    const mine = new AbortController();
    stream = mine;
    const heard = () => {
      if (stopped) return;
      clearTimeout(quiet);
      quiet = setTimeout(() => mine.abort(), waits.silent);
      on.link("live");
    };
    clearTimeout(quiet);
    quiet = setTimeout(() => mine.abort(), waits.silent);
    let wait = waits.again;
    try {
      await hub.events(tell, { ping: PING_S, text: true, signal: mine.signal, onBytes: heard });
      if (!stopped) on.link("connecting");
    } catch {
      if (stopped) return;
      on.link("down");
      try {
        await hub.whoami();
      } catch (err) {
        if (stopped) return;
        if (err instanceof HubError && err.status === 403) {
          clearTimeout(quiet);
          on.revoked();
          return;
        }
        wait = waits.down;
      }
    }
    clearTimeout(quiet);
    if (!stopped) retry = setTimeout(open, wait);
  };
  void open();

  return () => {
    stopped = true;
    clearTimeout(retry);
    clearTimeout(quiet);
    stream?.abort();
  };
}
