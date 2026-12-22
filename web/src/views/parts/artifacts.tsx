import { Room } from "../artifacts/Room";
import type { Drawn } from ".";

export const screen: Drawn = { draw: (route) => <Room route={route.view === "artifacts" ? route : { view: "artifacts" }} /> };
