import { PermissionsAndroid, Platform, type Permission } from "react-native";
import { requireOptionalNativeModule } from "expo";

/** What Health Connect holds for today so far, from 04:00, the way the hub's meal log counts days. */
export type HealthDay = {
  day: string;
  since: number;
  until: number;
  total_kcal: number | null;
  active_kcal: number | null;
  steps: number | null;
  exercise_min: number | null;
  exercise: { type: string; title: string | null; start: number; end: number; minutes: number }[];
  /** What the hub says he ate today, when it answered. */
  eaten_kcal?: number;
  /** Whether the hub took the report. */
  sent?: boolean;
};

/** Where the phone stands with Health Connect. */
export type HealthStatus = {
  /** available, update (Health Connect needs an update) or missing. */
  sdk: "available" | "update" | "missing";
  /** The reads granted: total, active, steps, exercise. */
  granted: string[];
  /** All four reads granted. */
  all: boolean;
  /** May read while the app is closed. */
  background: boolean;
  /** This phone's Health Connect offers reading while closed at all. */
  backgroundAvailable: boolean;
  /** When the hub last took a report, in seconds. */
  lastSync: number | null;
  lastError: string | null;
  /** The last report as JSON. */
  last: string | null;
};

type Native = {
  configure(hubs: string[], token: string | null): void;
  status(): Promise<HealthStatus>;
  request(): Promise<HealthStatus>;
  sync(): Promise<HealthDay | null>;
  openSettings(): boolean;
  openStore(): boolean;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloHealth") : null;

/** The reads the app asks for. From Android 14 Health Connect's permissions are the system's own. */
const READS = [
  "android.permission.health.READ_TOTAL_CALORIES_BURNED",
  "android.permission.health.READ_ACTIVE_CALORIES_BURNED",
  "android.permission.health.READ_STEPS",
  "android.permission.health.READ_EXERCISE",
];
const BACKGROUND = "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND";

async function request(n: Native): Promise<HealthStatus> {
  if (Number(Platform.Version) < 34) return n.request();
  const now = await n.status();
  if (now.sdk !== "available") return now;
  const wanted = now.backgroundAvailable ? [...READS, BACKGROUND] : READS;
  await PermissionsAndroid.requestMultiple(wanted as Permission[]);
  return n.status();
}

const NONE: HealthStatus = { sdk: "missing", granted: [], all: false, background: false, backgroundAvailable: false, lastSync: null, lastError: null, last: null };

/** The last report the phone kept, so a screen has numbers before the next read. */
export function lastDay(status: HealthStatus): HealthDay | null {
  if (!status.last) return null;
  try {
    return JSON.parse(status.last) as HealthDay;
  } catch {
    return null;
  }
}

/** Health Connect on the phone (modules/diablo-health), read only. Everything is a no-op off Android. */
export const health = {
  available: native != null,
  /** Hands the hubs and this device's token over, so reports go out while the app is closed. */
  configure: (hubs: string[], token: string | null) => native?.configure(hubs, token),
  status: async (): Promise<HealthStatus> => (native ? native.status() : NONE),
  request: async (): Promise<HealthStatus> => (native ? request(native) : NONE),
  sync: async (): Promise<HealthDay | null> => (native ? native.sync() : null),
  openSettings: () => native?.openSettings() ?? false,
  openStore: () => native?.openStore() ?? false,
};
