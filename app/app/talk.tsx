import { router } from "expo-router";
import { useEffect } from "react";

import { useSplit } from "../src/layout";
import { TalkPane } from "../src/ui/TalkPane";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/**
 * Talk on a phone: the conversation under a band. Split, Talk is the right half already, so
 * this page steps back to where it was opened from instead of stacking a second den.
 */
export default function Talk() {
  const split = useSplit();
  useEffect(() => {
    if (split) back();
  }, [split]);
  if (split) return null;
  return <TalkPane band onBack={back} />;
}
