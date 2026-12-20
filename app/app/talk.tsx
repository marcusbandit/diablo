import { router, useIsFocused } from "expo-router";
import { useEffect } from "react";

import { MAIN } from "../src/engine/engine";
import { useFocus } from "../src/focus";
import { openTalk, useSplit } from "../src/layout";
import { TalkPane } from "../src/ui/TalkPane";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/**
 * A line opened from elsewhere (where a memory came from, a trip's message): on a phone the
 * conversation it belongs to, on top, so back returns to where it was opened from. Split, Talk is
 * the right half already, so this steps back to it instead of stacking a second one.
 */
export default function Talk() {
  const split = useSplit();
  const focus = useFocus();
  const focused = useIsFocused();
  useEffect(() => {
    if (split) openTalk();
  }, [split]);
  if (split) return null;
  return <TalkPane band open={focused} onBack={back} section={focus?.section ?? MAIN} />;
}
