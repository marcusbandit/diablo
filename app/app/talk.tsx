import { useEffect } from "react";

import { openTalk } from "../src/layout";

/**
 * The conversation is home on a phone and the right half when split, so an old way in to Talk
 * steps back to it instead of stacking a second one.
 */
export default function Talk() {
  useEffect(() => openTalk(), []);
  return null;
}
