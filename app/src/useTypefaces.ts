import { useFonts } from "expo-font";

import { font } from "./tokens";

export function useTypefaces(): boolean {
  const [loaded, failed] = useFonts({
    [font.display]: require("../assets/fonts/BricolageGrotesque-Medium.ttf"),
    [font.displayHeavy]: require("../assets/fonts/BricolageGrotesque-ExtraBold.ttf"),
  });
  return loaded || failed != null;
}
