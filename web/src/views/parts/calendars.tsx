import { Calendars } from "../calendars/Calendars";
import type { Drawn } from ".";

export const screen: Drawn = { draw: () => <Calendars />, wakes: "calendars" };
