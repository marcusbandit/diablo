import { health, type HealthDay } from "../modules/diablo-health";

/** How often coming back to the app reads Health Connect again; the background report runs every half hour. */
const EVERY_MS = 10 * 60_000;

let lastAt = 0;
let running: Promise<HealthDay | null> | null = null;

/** Reads today from Health Connect and sends it to the hub, at most every ten minutes unless forced. */
export function syncHealth(force = false): Promise<HealthDay | null> {
  if (!health.available) return Promise.resolve(null);
  if (running) return running;
  if (!force && Date.now() - lastAt < EVERY_MS) return Promise.resolve(null);
  lastAt = Date.now();
  running = health
    .sync()
    .catch(() => null)
    .finally(() => {
      running = null;
    });
  return running;
}
