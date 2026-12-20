import { useEffect, useState } from "react";
import { AppState } from "react-native";

import { type Scene, turns } from "./autoMic";

const inFront = () => AppState.currentState === "active" || AppState.currentState === "unknown";

export function useAppActive(): boolean {
  const [on, setOn] = useState(inFront);
  useEffect(() => {
    const sub = AppState.addEventListener("change", () => setOn(inFront()));
    return () => sub.remove();
  }, []);
  return on;
}

const after = (ms: number, run: () => void) => {
  const timer = setTimeout(run, ms);
  return () => clearTimeout(timer);
};

export function useAutoMic(scene: Scene, question: string | null, mic: { open: () => void; cancel: () => void }) {
  const [auto] = useState(() => turns({ open: () => latest.open(), cancel: () => latest.cancel(), after }));
  const [latest] = useState({ ...mic });
  Object.assign(latest, mic);
  useEffect(() => auto.see(scene, question));
  useEffect(() => () => auto.drop(), [auto]);
  return auto;
}
