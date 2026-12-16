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

  return {
    get: () => now,
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
    tap(key: string, text: string, persona: string | null) {
      if (now.key === key && !now.failed) return deps.hush();
      const mine = ++run;
      const reopen = deps.pauseMic() || now.reopen;
      set({ key, failed: false, reopen });
      void deps
        .play(text, persona)
        .catch((): Played => "failed")
        .then((how) => {
          if (mine !== run) return;
          const owed = now.reopen;
          set(how === "failed" ? { key, failed: true, reopen: false } : REPLAY_IDLE);
          if (owed) deps.openMic();
        });
    },
    shut() {
      if (now.reopen) set({ ...now, reopen: false });
    },
    drop() {
      run++;
      if (now !== REPLAY_IDLE) set(REPLAY_IDLE);
    },
  };
}
