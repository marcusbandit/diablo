import { Chats } from "../chats/Chats";
import type { Drawn } from ".";

export const screen: Drawn = { draw: () => <Chats />, wakes: "chats" };
