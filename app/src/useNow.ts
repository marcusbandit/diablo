import { useEffect, useState } from "react";

/** The time in unix seconds, ticking every `ms` while `on`; a clock that only runs when shown. */
export function useNow(on: boolean, ms = 1000): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!on) return;
    setNow(Date.now() / 1000);
    const timer = setInterval(() => setNow(Date.now() / 1000), ms);
    return () => clearInterval(timer);
  }, [on, ms]);
  return on ? now : Date.now() / 1000;
}
