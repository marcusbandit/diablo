import type { ComponentProps } from "react";

import { liveLine } from "../live";
import { MoodBlock } from "../MoodBlock";
import { S } from "../strings";
import { useEngine } from "../useEngine";
import { useDoing, useMood } from "../useMood";
import { useNow } from "../useNow";

export function LiveBlock({ headline, ...rest }: { headline: string } & Omit<ComponentProps<typeof MoodBlock>, "mood" | "label">) {
  const { busy, turns } = useEngine((s) => ({ busy: s.busy, turns: s.turns }));
  const now = useNow(busy.length > 0 || Object.keys(turns).length > 0);
  const state = useDoing();
  return <MoodBlock {...rest} mood={{ ...useMood(), headline }} label={liveLine(busy, turns, now) ?? S.state[state]} />;
}
