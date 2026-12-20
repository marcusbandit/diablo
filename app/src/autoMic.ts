import type { Mic } from "./practiceIO";

export const AUTO_WAIT_MS = 45_000;
export const SETTLE_MS = 300;
export const COACH_DUE_MS = 2_000;

export type Scene = {
  speaking: boolean;
  asking: boolean;
  ask: boolean;
  here: boolean;
  coach: boolean;
  busy: boolean;
  replaying: boolean;
  writing: boolean;
  phase: Mic["phase"];
};

export const opensNow = (s: Scene): boolean =>
  s.speaking && s.asking && !s.ask && s.here && !s.coach && !s.busy && !s.replaying && !s.writing && s.phase === "ready";

export type TurnDeps = {
  open: () => void;
  cancel: () => void;
  after: (ms: number, run: () => void) => () => void;
};

export function turns(deps: TurnDeps) {
  let scene: Scene | null = null;
  let seen: string | null = null;
  let target: string | null = null;
  let owed = false;
  let shown = false;
  let due = false;
  let mine = false;
  let undue = () => undefined as void;
  let unsettle: (() => void) | null = null;

  const settle = () => {
    unsettle?.();
    unsettle = null;
  };
  const look = () => {
    const ready = owed && shown && !due && scene != null && opensNow(scene);
    if (!ready) return settle();
    unsettle ??= deps.after(SETTLE_MS, () => {
      unsettle = null;
      if (!owed || !shown || due || !scene || !opensNow(scene)) return;
      owed = false;
      mine = true;
      deps.open();
    });
  };
  const expect = (on: boolean) => {
    undue();
    undue = () => undefined;
    due = on;
    if (on)
      undue = deps.after(COACH_DUE_MS, () => {
        due = false;
        look();
      });
  };

  return {
    begin(spoken: boolean, id: string | null) {
      owed = id != null;
      target = id;
      shown = scene?.asking === true && seen === id;
      expect(spoken && !scene?.coach);
      look();
    },
    used() {
      owed = false;
      mine = false;
      settle();
    },
    hold(): boolean {
      if (!mine) return false;
      mine = false;
      owed = shown = true;
      target = seen;
      return true;
    },
    see(next: Scene, id: string | null) {
      const was = scene;
      scene = next;
      if (next.coach) expect(false);
      const moved = seen != null && id !== seen;
      seen = id;
      if (next.asking && id === target) shown = true;
      else if (shown) owed = false;
      if (next.asking && next.phase === "ready" && was && ((next.speaking && !was.speaking) || (!next.ask && was.ask))) {
        owed = shown = true;
        target = id;
      }
      if (mine && next.phase === "listening" && (moved || !next.asking || (was?.here && !next.here))) {
        mine = false;
        deps.cancel();
      } else if (next.phase === "ready" && was && was.phase !== "ready") mine = false;
      look();
    },
    drop() {
      scene = null;
      owed = shown = mine = false;
      expect(false);
      settle();
    },
  };
}
