import { Redirect, router } from "expo-router";

import { useSplit } from "../src/layout";
import { TalkPane } from "../src/ui/TalkPane";

const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

/** Talk on a phone: the conversation under a band. Split, Talk is the right half already. */
export default function Talk() {
  if (useSplit()) return <Redirect href="/" />;
  return <TalkPane band onBack={back} />;
}
