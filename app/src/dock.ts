/** The gap between the composer's pill and a menu over it. */
export const MENU_GAP = 8;

/** What the keyboard is doing: its height as keyboard-controller gives it, 0 down to minus the full height, and how far open it is, 0 to 1. */
export type Keys = { height: number; progress: number };

/** How far the page is lifted by the keyboard. */
export function lifted(keys: Keys): number {
  "worklet";
  return -keys.height;
}

/** The room under the composer: its own margin, and the navigation bar's while no keyboard covers that. */
export function under(keys: Keys, inset: number, pad: number): number {
  "worklet";
  return pad + inset * (1 - keys.progress);
}

/** Where a menu over the composer ends, up from the bottom of the page: just above the pill, wherever the keyboard holds it. */
export function menuBottom(keys: Keys, inset: number, pad: number, pill: number): number {
  "worklet";
  return lifted(keys) + under(keys, inset, pad) + pill + MENU_GAP;
}
