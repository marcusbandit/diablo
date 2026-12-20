/** A line moves up this far before it fills the narrow form: room for the letters typed while it is measured. */
export const EARLY = 26;

/** Once above the controls the text only goes back when it is this much shorter than the point it left at. */
export const BACK = 28;

/** More letters than one line holds on any screen. Past this nothing is measured. */
export const MEASURED = 240;

/** How much of the window the text may take before it scrolls, in lines. */
const SHARE = 0.2;
const FEWEST = 3;
const MOST = 6;

/**
 * Whether the text stands above the controls at full width. `width` is the text on one line and
 * `room` what the compact form has for it, so the answer never depends on the form it is in now;
 * `was` only keeps it from going back and forth at the boundary.
 */
export function above(was: boolean, text: string, width: number, room: number): boolean {
  if (!text) return false;
  if (text.includes("\n") || text.length > MEASURED) return true;
  if (room <= 0) return was;
  return width > room - EARLY - (was ? BACK : 0);
}

/** What the compact form leaves for the text between the plus and `controls`, each with its gap. */
export function compactRoom(inner: number, plus: number, controls: number[], gap: number, pad: number): number {
  return inner - plus - controls.reduce((sum, w) => sum + w + gap, gap) - pad * 2;
}

/**
 * The style of the field's holder once the text stands above the controls. It is drawn `aside` to
 * the right and `rise` lower, so the switch lands where the text was, and the field inside eases
 * back by the same amount. Android hands a touch only to a view whose own moved box holds it, so
 * the holder reaches back by as much as it moves: its box then covers the whole field at rest, and
 * a tap on any line puts the cursor there. It takes the same room as without the reach.
 */
export function heldAbove(rise: number, aside: number) {
  const transform: [{ translateX: number }, { translateY: number }] = [{ translateX: aside }, { translateY: rise }];
  return { marginTop: -rise, paddingTop: rise, marginLeft: -aside, paddingLeft: aside, marginBottom: rise, transform };
}

/** The tallest the text gets before it scrolls: always whole lines, so none is cut at rest. */
export function tallest(windowHeight: number, line: number, pad: number): number {
  const lines = Math.min(MOST, Math.max(FEWEST, Math.floor((windowHeight * SHARE) / line)));
  return lines * line + pad * 2;
}
