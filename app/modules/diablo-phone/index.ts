import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo";

/** A trip as the phone reads it from Google Maps' navigation notification. */
export type Trip = {
  active: boolean;
  app: string;
  destination: string | null;
  eta: string | null;
  eta_ts: number | null;
  remaining_distance: string | null;
  remaining_time: string | null;
  remaining_s: number | null;
  next: string | null;
  next_distance: string | null;
  lines: string[];
  started: number;
  updated: number;
};

/** Where the phone stands with reading trips. */
export type TripStatus = {
  /** He gave Diablo notification access. */
  access: boolean;
  trip: Trip | null;
  /** When a trip last reached the hub, in seconds. */
  lastSent: number | null;
  lastError: string | null;
  /** The phone's own line to the hub is open: commands arrive on it. */
  linked: boolean;
};

/** Where the phone stands with calls by name. */
export type CallStatus = {
  /** Diablo may read the contacts, so a name finds its number. */
  contacts: boolean;
  /** Diablo may place a call himself; without it the dialer opens with the number. */
  calls: boolean;
};

/** One intent filter: what an app answers to. */
export type Filter = {
  actions: string[];
  categories: string[];
  data: Partial<Record<"scheme" | "host" | "port" | "path" | "pathPrefix" | "pathPattern" | "pathSuffix" | "pathAdvancedPattern" | "mimeType", string>>[];
  auto_verify: boolean;
};

export type Component = {
  name: string;
  permission: string | null;
  filters: Filter[];
  authority?: string | null;
  read_permission?: string | null;
  write_permission?: string | null;
  grant_uri?: boolean;
};

export type ShortcutIntent = { action?: string; data?: string; package?: string; class?: string; type?: string; categories?: string[]; extras?: Record<string, string | null>; url_template?: string; parameters?: { name: string | null; key: string | null; required: boolean }[] };

export type Shortcut = { id: string | null; label: string | null; long_label: string | null; enabled: boolean; intents: ShortcutIntent[]; source: "static" | "dynamic" | "pinned" };

export type Capability = { name: string | null; intents: ShortcutIntent[]; parameters: { name: string | null; key: string | null; required: boolean }[]; shortcut_fulfillment?: boolean };

/** One installed app's hooks. */
export type AppHooks = {
  package: string;
  label: string;
  version: string | null;
  system: boolean;
  launchable: boolean;
  activities: Component[];
  services: Component[];
  receivers: Component[];
  providers: Component[];
  shortcuts: Shortcut[];
  capabilities: Capability[];
  dynamic_shortcuts: "read" | "not readable";
};

export type Audit = { generated: number; device: string; sdk: number; apps: AppHooks[] };

type Native = {
  configure(hubs: string[], token: string | null): void;
  tripStatus(): { access: boolean; trip: string | null; lastSent: number | null; lastError: string | null; linked: boolean };
  openTripAccess(): boolean;
  callStatus?(): CallStatus;
  usageStatus?(): { access: boolean };
  openUsageAccess?(): boolean;
  audit(): Promise<string>;
  lastAudit(): Promise<string | null>;
  uploadAudit(): Promise<{ apps: number }>;
  shareAudit(): boolean;
  appIcon(pkg: string): Promise<string | null>;
  saveAudit(name: string): Promise<boolean>;
  addListener(event: "onAuditProgress", fn: (p: { done: number; total: number }) => void): { remove(): void };
};

const native = Platform.OS === "android" ? requireOptionalNativeModule<Native>("DiabloPhone") : null;

const NONE: TripStatus = { access: false, trip: null, lastSent: null, lastError: null, linked: false };

function parse<T>(raw: string | null): T | null {
  if (!raw) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

/** Trips, phone commands and the hook audit (modules/diablo-phone). Everything is a no-op off Android. */
export const phone = {
  available: native != null,
  /** Hands the hubs and this device's token over: trips and commands then run while the app is closed. */
  configure: (hubs: string[], token: string | null) => native?.configure(hubs, token),
  tripStatus: (): TripStatus => {
    if (!native) return NONE;
    const s = native.tripStatus();
    return { ...s, trip: parse<Trip>(s.trip) };
  },
  openTripAccess: () => native?.openTripAccess() ?? false,
  callStatus: (): CallStatus => native?.callStatus?.() ?? { contacts: false, calls: false },
  /** Usage access: the hub may ask which app is in front, for the bedtime nudge. */
  usageAccess: (): boolean => native?.usageStatus?.().access ?? false,
  openUsageAccess: () => native?.openUsageAccess?.() ?? false,
  audit: async (): Promise<Audit | null> => (native ? parse<Audit>(await native.audit()) : null),
  lastAudit: async (): Promise<Audit | null> => (native ? parse<Audit>(await native.lastAudit()) : null),
  uploadAudit: async (): Promise<number> => (native ? (await native.uploadAudit()).apps : 0),
  shareAudit: () => native?.shareAudit() ?? false,
  /** An installed app's icon as a file URI, or null off Android or when it has none. Rejects when reading it failed. */
  appIcon: async (pkg: string): Promise<string | null> => (native ? native.appIcon(pkg) : null),
  saveAudit: async (name: string): Promise<boolean> => (native ? native.saveAudit(name) : false),
  onAuditProgress: (fn: (p: { done: number; total: number }) => void) => native?.addListener("onAuditProgress", fn) ?? { remove() {} },
};
