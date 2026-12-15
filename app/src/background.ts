import { AppState } from "react-native";

import { outbox } from "../modules/diablo-outbox";
import { engine } from "./useEngine";

outbox.onStart(async () => {
  if (AppState.currentState !== "active") engine.setForeground(false);
  return engine.deliver();
});
