import { Linking } from "react-native";

/** A page to open once its address arrives. On the phone the system browser opens it; nothing waits. */
export type Opener = { go(url: string): void; drop(): void };

/** Called in the tap itself, so a browser lets the page open after the hub answers. */
export function opener(): Opener {
  return {
    go: (url) => void Linking.openURL(url).catch(() => undefined),
    drop: () => undefined,
  };
}
