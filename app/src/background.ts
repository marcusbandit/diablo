import { AppState } from "react-native";

import { outbox } from "../modules/diablo-outbox";
import { engine } from "./useEngine";

outbox.onStart(async () => {
  if (AppState.currentState !== "active") engine.setForeground(false);
  await engine.start();
  return engine.deliver();
});
