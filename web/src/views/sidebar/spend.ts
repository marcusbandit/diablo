import type { UsageReport } from "@diablo/hub";
import { useEffect, useState } from "react";
import { useHub } from "../../lib/hub";

/** What the services cost today, or null while no service has a price for it. */
export function spentToday(report: UsageReport): number | null {
  const costs = report.services.map((s) => s.today.cost).filter((c): c is number => typeof c === "number");
  return costs.length ? costs.reduce((a, b) => a + b, 0) : null;
}

export function spentWords(value: number): string {
  if (value === 0) return "$0";
  if (value < 0.005) return "<$0.01";
  const cents = Math.round(value * 100) / 100;
  if (cents < 10) return `$${cents.toFixed(2)}`;
  const tenths = Math.round(value * 10) / 10;
  if (tenths < 100) return `$${tenths.toFixed(1)}`;
  return `$${Math.round(value)}`;
}

const EVERY = 5 * 60_000;

/** Today's spend for the sidebar, read again every few minutes while the page is shown. */
export function useSpentToday(on: boolean): string | null {
  const { hub, link } = useHub();
  const [spent, setSpent] = useState<number | null>(null);
  useEffect(() => {
    if (!on || link !== "live") {
      setSpent(null);
      return;
    }
    let gone = false;
    const load = () => {
      if (document.visibilityState !== "visible") return;
      hub.usage().then(
        (report) => !gone && setSpent(spentToday(report)),
        () => {},
      );
    };
    load();
    const timer = window.setInterval(load, EVERY);
    document.addEventListener("visibilitychange", load);
    return () => {
      gone = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [hub, link, on]);
  return on && spent !== null ? spentWords(spent) : null;
}
