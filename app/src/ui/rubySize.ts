/** How far the reading over a kanji is dimmed under it. */
export const RUBY_OPACITY = 0.72;

export function rubySize(size: number, lineHeight = Math.round(size * 1.5)) {
  const small = Math.round(size * 0.52 * 2) / 2;
  const line = Math.ceil(small * 1.2);
  const tuck = Math.max(0, Math.round((lineHeight - size) / 2));
  const drop = Math.round(((lineHeight - size) / 2 + size * 0.05) * 2) / 2;
  return { size: small, line, extra: line - tuck, drop, tuck };
}
