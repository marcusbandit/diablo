export type Played = "played" | "stopped" | "failed";

export type Replaying = { key: string | null; failed: boolean; reopen: boolean };

export type ReplayDeps = {
  play: (text: string, persona: string | null) => Promise<Played>;
  hush: () => void;
  pauseMic: () => boolean;
  openMic: () => void;
};

export const REPLAY_IDLE: Replaying = { key: null, failed: false, reopen: false };

export function replayer(deps: ReplayDeps) {
  let now = REPLAY_IDLE;
  let run = 0;
  const listeners = new Set<() => void>();
  const set = (next: Replaying) => {
    now = next;
    listeners.forEach((fn) => fn());
  };

  const start = (key: string | null, play: () => Promise<Played>, reopen: boolean) => {
    const mine = ++run;
    set({ key, failed: false, reopen });
    void play()
      .catch((): Played => "failed")
      .then((how) => {
        if (mine !== run) return;
        const owed = now.reopen;
        set(how === "failed" && key !== null ? { key, failed: true, reopen: false } : REPLAY_IDLE);
        if (owed) deps.openMic();
      });
  };
  const drop = () => {
    run++;
    if (now !== REPLAY_IDLE) set(REPLAY_IDLE);
  };

  return {
    get: () => now,
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
    tap(key: string, text: string, persona: string | null) {
      if (now.key === key && !now.failed) return deps.hush();
      start(key, () => deps.play(text, persona), deps.pauseMic() || now.reopen);
    },
    /** Like tap, for a sound that is no line of the coach: a tap on it while it plays stops it. */
    sound(key: string, play: () => Promise<Played>) {
      if (now.key === key && !now.failed) return deps.hush();
      start(key, play, deps.pauseMic() || now.reopen);
    },
    take(text: string, persona: string | null) {
      if (!now.reopen) {
        drop();
        return false;
      }
      start(null, () => deps.play(text, persona), true);
      return true;
    },
    shut() {
      if (now.reopen) set({ ...now, reopen: false });
    },
    drop,
  };
}
