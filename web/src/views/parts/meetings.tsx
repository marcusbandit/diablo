import { Meetings } from "../meetings/Meetings";
import type { Drawn } from ".";

export const screen: Drawn = { draw: () => <Meetings />, wakes: "meetings" };
