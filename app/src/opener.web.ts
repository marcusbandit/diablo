import type { Opener } from "./opener";

export type { Opener } from "./opener";

/**
 * A browser blocks a new tab opened after an await, so the tab opens in the tap itself and gets
 * its address once the hub answers; a sign-in that failed closes it again.
 */
export function opener(): Opener {
  const tab = window.open("", "_blank");
  return {
    go: (url) => {
      if (tab && !tab.closed) {
        tab.opener = null;
        tab.location.href = url;
      } else window.open(url, "_blank", "noopener");
    },
    drop: () => tab?.close(),
  };
}
