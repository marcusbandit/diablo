import { createContext } from "react";

import { MAIN } from "../engine/engine";

/** The chat the blocks are drawn in, so a button that says something says it there. */
export const BlockSection = createContext(MAIN);
