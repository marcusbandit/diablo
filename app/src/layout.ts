import { router } from "expo-router";
import { createContext, useContext } from "react";

/** From this width in dp the app shows two halves: what is open on the left, Talk on the right. */
export const WIDE = 600;

/** Whether the screen is split: unfolded, a book fold or a wide browser. The split sits on the hinge. */
export const SplitContext = createContext(false);

export const useSplit = () => useContext(SplitContext);

/** The conversation is home: step back to it rather than stacking a second one. */
export function openTalk() {
  if (router.canDismiss()) router.dismissTo("/");
  else router.replace("/");
}
