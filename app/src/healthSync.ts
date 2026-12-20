import { health, type HealthDay } from "../modules/diablo-health";

/** How often coming back to the app reads Health Connect again; the background report runs every half hour. */
const EVERY_MS = 10 * 60_000;

let lastAt = 0;
let running: Promise<HealthDay | null> | null = null;
let after: Promise<HealthDay | null> | null = null;

/**
 * Reads today from Health Connect and sends it to the hub, at most every ten minutes unless forced. Forced
 * while one runs, another follows it, since the running one may have looked before he allowed something.
 */
export function syncHealth(force = false): Promise<HealthDay | null> {
  if (!health.available) return Promise.resolve(null);
  if (running) {
    if (!force) return running;
    after ??= running.then(() => {
      after = null;
      return syncHealth(true);
    });
    return after;
  }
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

/** The hub's meal log changed while the app is open: the change goes to Health Connect now, not in a quarter hour. */
export function syncMeals(): void {
  if (health.available) void health.syncMeals().catch(() => false);
}

const PHONE_EVERY_MS = 2 * 60_000;
let phoneAt = 0;

/** Sends the phone's status and location to the hub, at most every two minutes unless forced. */
export function reportPhone(force = false): Promise<void> {
  if (!health.available) return Promise.resolve();
  if (!force && Date.now() - phoneAt < PHONE_EVERY_MS) return Promise.resolve();
  phoneAt = Date.now();
  return health.reportPhone().catch(() => undefined);
}
