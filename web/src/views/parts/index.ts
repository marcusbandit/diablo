import type { PartScreen } from "@diablo/hub";
import type { ReactElement } from "react";
import type { Route } from "../../lib/route";

/** How the app draws a page of one of the hub's parts. `wakes` is the hub event that can bring its first content. */
export type Drawn = { draw: (route: Route) => ReactElement; wakes?: string };

const files = import.meta.glob<{ screen: Drawn }>("./*.tsx", { eager: true });

/** By the page's id, which is the name of its file here. */
export const SCREENS: Record<string, Drawn> = Object.assign(
  Object.create(null),
  Object.fromEntries(Object.entries(files).map(([path, file]) => [path.slice(2, -4), file.screen])),
);

/** Where the hub's menu has the memory (hub/part.py Screen). */
export const MEMORY = 40;

/** The hub's pages this app can draw. */
export const drawn = (screens: PartScreen[]): PartScreen[] => screens.filter((s) => SCREENS[s.id]);
