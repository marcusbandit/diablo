export const MENU_GAP = 8;

export type Keys = { height: number; progress: number };

export function lifted(keys: Keys): number {
  "worklet";
  return -keys.height;
}

export function under(keys: Keys, inset: number, pad: number): number {
  "worklet";
  return pad + inset * (1 - keys.progress);
}

export function menuBottom(keys: Keys, inset: number, pad: number, pill: number): number {
  "worklet";
  return lifted(keys) + under(keys, inset, pad) + pill + MENU_GAP;
}
