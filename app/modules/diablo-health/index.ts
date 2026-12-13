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

/** Where the phone stands with Health Connect and with location. */
export type HealthStatus = {
  /** available, update (Health Connect needs an update) or missing. */
  sdk: "available" | "update" | "missing";
  /** Of the four reads the day card needs: total, active, steps, exercise, the ones granted. */
  granted: string[];
  /** Every record kind that is granted, by the hub's names. */
  kinds: string[];
  /** How many record kinds this phone's Health Connect offers. */
  total: number;
  /** Every offered kind granted. */
  all: boolean;
  /** May read while the app is closed. */
  background: boolean;
  /** This phone's Health Connect offers reading while closed at all. */
  backgroundAvailable: boolean;
  /** May read data from before the first yes. */
  history: boolean;
  historyAvailable: boolean;
  /** Where location stands: no, only while the app is open, or all the time. */
  location: "none" | "while_using" | "always";
  /** When the hub last took a report, in seconds. */
  lastSync: number | null;
  lastError: string | null;
  /** The last report as JSON. */
  last: string | null;
  /** May write the hub's meals to Health Connect. */
  mealsWrite: boolean;
  mealsWater: boolean;
  /** May read the food other apps wrote there. */
  mealsRead: boolean;
  /** Why the meals last failed to go over, or null. */
  mealsError: string | null;
};

type Native = {
  configure(hubs: string[], token: string | null): void;
  status(): Promise<HealthStatus>;
  request(meals: boolean): Promise<HealthStatus>;
  wanted(): Promise<string[]>;
  wantedForMeals(): Promise<string[]>;
  sync(): Promise<HealthDay | null>;
  syncMeals(): Promise<boolean>;
  reportPhone(): Promise<string | null>;
  openSettings(): boolean;
  openAppSettings(): boolean;
  openStore(): boolean;
  openGoogleHealth(): boolean;
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloHealth") : null;

/** From Android 14 Health Connect's permissions are the system's own, so they are asked like any other. */
async function request(n: Native, meals: boolean): Promise<HealthStatus> {
  if (Number(Platform.Version) < 34) return n.request(meals);
  const now = await n.status();
  if (now.sdk !== "available") return now;
  await PermissionsAndroid.requestMultiple((await (meals ? n.wantedForMeals() : n.wanted())) as Permission[]);
  return n.status();
}

/** Location is asked in two steps, as Android wants it: first while the app is open, then all the time. */
async function requestLocation(n: Native, always: boolean): Promise<HealthStatus> {
  const P = PermissionsAndroid.PERMISSIONS;
  const now = await n.status();
  if (now.location === "none") {
    await PermissionsAndroid.requestMultiple([P.ACCESS_FINE_LOCATION, P.ACCESS_COARSE_LOCATION]);
  } else if (always && now.location === "while_using") {
    await PermissionsAndroid.request(P.ACCESS_BACKGROUND_LOCATION);
  }
  return n.status();
}

const NONE: HealthStatus = {
  sdk: "missing",
  granted: [],
  kinds: [],
  total: 0,
  all: false,
  background: false,
  backgroundAvailable: false,
  history: false,
  historyAvailable: false,
  location: "none",
  lastSync: null,
  lastError: null,
  last: null,
  mealsWrite: false,
  mealsWater: false,
  mealsRead: false,
  mealsError: null,
};

/** The last report the phone kept, so a screen has numbers before the next read. */
export function lastDay(status: HealthStatus): HealthDay | null {
  if (!status.last) return null;
  try {
    return JSON.parse(status.last) as HealthDay;
  } catch {
    return null;
  }
}

/** Health Connect and the phone's own status (modules/diablo-health). Only the meal log is written. Everything is a no-op off Android. */
export const health = {
  available: native != null,
  /** Hands the hubs and this device's token over, so reports go out while the app is closed. */
  configure: (hubs: string[], token: string | null) => native?.configure(hubs, token),
  status: async (): Promise<HealthStatus> => (native ? native.status() : NONE),
  request: async (): Promise<HealthStatus> => (native ? request(native, false) : NONE),
  /** Asks only for what the meal log needs: writing meals and water, reading food, the past, and while closed. */
  requestMeals: async (): Promise<HealthStatus> => (native ? request(native, true) : NONE),
  requestLocation: async (always = false): Promise<HealthStatus> => (native ? requestLocation(native, always) : NONE),
  sync: async (): Promise<HealthDay | null> => (native ? native.sync() : null),
  /** Writes the hub's newest meals to Health Connect. */
  syncMeals: async (): Promise<boolean> => (native ? native.syncMeals() : false),
  /** Reads the phone's status and location now and sends them to the hub. */
  reportPhone: async (): Promise<void> => {
    await native?.reportPhone();
  },
  openSettings: () => native?.openSettings() ?? false,
  openAppSettings: () => native?.openAppSettings() ?? false,
  openStore: () => native?.openStore() ?? false,
  openGoogleHealth: () => native?.openGoogleHealth() ?? false,
};
