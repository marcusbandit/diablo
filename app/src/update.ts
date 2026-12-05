import type { AppRelease } from "./engine/wire";

/** A build of the app: its package, the version a person reads and the code Android compares. */
export type Build = { package: string; name: string; code: number };

/** What Android reads from a downloaded APK. */
export type Archive = Build & { sameSigner: boolean };

/** The phone's side: what is installed, the download, and Android's package installer. */
export type Installer = {
  available: boolean;
  installed(): Build | null;
  /** Downloads to the app's cache and resolves with the file's uri; `onProgress` gets the bytes so far and the size, or -1 when the server did not say. */
  download(uri: string, headers: Record<string, string>, name: string, onProgress: (written: number, total: number) => void): Promise<string>;
  archive(path: string): Archive | null;
  canInstall(): boolean;
  openInstallSettings(): boolean;
  install(path: string): boolean;
};

/** Where releases come from: the hub that answers. Null means no hub answered. */
export type ReleaseSource = {
  release(): Promise<{ release: AppRelease | null } | null>;
  apk(tag: string): { uri: string; headers: Record<string, string> } | null;
};

export type UpdatePhase =
  /** Not checked yet, or this is not a phone. */
  | "idle"
  | "checking"
  /** The newest release is the one installed, or older. */
  | "current"
  /** No hub answered the check. */
  | "offline"
  | "available"
  | "downloading"
  /** Downloaded and handed to Android's installer; a tap hands it over again. */
  | "ready"
  /** Downloaded, and Android wants a yes in its settings before the app may install it. */
  | "allow"
  | "failed";

/** Why an update stopped. */
export type UpdateFailure = "download" | "older" | "signer" | "package" | "install";

export type UpdateState = {
  installed: Build | null;
  release: AppRelease | null;
  phase: UpdatePhase;
  /** 0 to 1 while downloading, -1 when the hub did not say how big it is. */
  progress: number;
  failure: UpdateFailure | null;
  /** Put away with Later in this run of the app; the next launch offers it again. */
  dismissed: boolean;
  checkedAt: number;
};

/** Refusals a second download of the same build would only repeat. */
const FINAL: ReadonlySet<UpdateFailure> = new Set(["older", "signer", "package"]);

/** A check on returning to the front waits this long after the last one. */
export const CHECK_EVERY_MS = 3 * 60 * 60_000;
/** After no hub answered, the next check waits this long. */
export const RETRY_MS = 5 * 60_000;

const SEMVER = /^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+.*)?$/;

/** Orders two versions as semver: negative when `a` is older. Null when either does not parse. */
export function compareVersions(a: string, b: string): number | null {
  const x = SEMVER.exec(a.trim());
  const y = SEMVER.exec(b.trim());
  if (!x || !y) return null;
  for (let i = 1; i <= 3; i++) {
    const d = Number(x[i]) - Number(y[i]);
    if (d) return d;
  }
  if (!x[4] || !y[4]) return x[4] ? -1 : y[4] ? 1 : 0;
  const p = x[4].split(".");
  const q = y[4].split(".");
  for (let i = 0; i < Math.max(p.length, q.length); i++) {
    if (p[i] === undefined) return -1;
    if (q[i] === undefined) return 1;
    const pn = /^\d+$/.test(p[i]);
    const qn = /^\d+$/.test(q[i]);
    if (pn && qn) {
      const d = Number(p[i]) - Number(q[i]);
      if (d) return d;
    } else if (pn !== qn) return pn ? -1 : 1;
    else if (p[i] !== q[i]) return p[i] < q[i] ? -1 : 1;
  }
  return 0;
}

/** True only when `release` is newer than `installed`; a version that does not parse is never newer. */
export function isNewer(release: string, installed: string): boolean {
  const order = compareVersions(release, installed);
  return order != null && order > 0;
}

/**
 * The app updating itself. A check asks the hub for the newest release and offers it only when it
 * is newer than the installed build. An update downloads the APK from the hub, lets Android read
 * what it is, and hands it to the package installer only when it is this app, signed with the
 * same key, with a higher version code.
 */
export class Updater {
  state: UpdateState;
  private listeners = new Set<() => void>();
  private path: string | null = null;
  private triedAt = 0;

  constructor(
    private readonly installer: Installer,
    private readonly source: ReleaseSource,
    private readonly now: () => number = Date.now,
  ) {
    this.state = { installed: installer.available ? installer.installed() : null, release: null, phase: "idle", progress: 0, failure: null, dismissed: false, checkedAt: 0 };
  }

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  };

  getState = () => this.state;

  private set(patch: Partial<UpdateState>) {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((fn) => fn());
  }

  /** Whether a check now would ask the hub: always on demand, otherwise once every few hours. */
  due(force = false): boolean {
    const { phase, checkedAt, installed } = this.state;
    if (!this.installer.available || !installed) return false;
    if (phase === "checking" || phase === "downloading") return false;
    if (force) return true;
    if (phase === "ready" || phase === "allow") return false;
    if (this.triedAt > checkedAt && this.now() - this.triedAt < RETRY_MS) return false;
    return !checkedAt || this.now() - checkedAt >= CHECK_EVERY_MS;
  }

  /** Asks the hub for the newest release. `force` is Check for updates in Settings. */
  async check(force = false): Promise<void> {
    if (!this.due(force)) return;
    const { phase: before, failure } = this.state;
    this.triedAt = this.now();
    this.set({ phase: "checking" });
    const answer = await this.source.release().catch(() => null);
    const installed = this.state.installed!;
    if (!answer) {
      this.set({ phase: before === "idle" || before === "current" || before === "offline" ? "offline" : before });
      return;
    }
    const release = answer.release;
    this.set({ checkedAt: this.now() });
    if (!release || !isNewer(release.version, installed.name)) {
      this.path = null;
      this.set({ release: null, phase: "current", failure: null });
      return;
    }
    const same = this.state.release?.tag === release.tag;
    // The same build keeps where it got to: handed to Android, waiting for its yes, or refused for good.
    if (same && (before === "ready" || before === "allow" || (before === "failed" && failure && FINAL.has(failure)))) {
      this.set({ release, phase: before });
      return;
    }
    if (!same) this.path = null;
    this.set({ release, phase: "available", failure: null, ...(same ? null : { dismissed: false }) });
  }


  /** Later: the den lets it be until the app starts again. Settings still shows it. */
  dismiss() {
    this.set({ dismissed: true });
  }

  /** Downloads the offered release and hands it to Android. */
  async update(): Promise<void> {
    const { release, installed, phase } = this.state;
    if (!release || !installed || phase === "downloading") return;
    if ((phase === "ready" || phase === "allow") && this.path) {
      this.handOver();
      return;
    }
    const where = this.source.apk(release.tag);
    if (!where) {
      this.set({ phase: "failed", failure: "download" });
      return;
    }
    this.set({ phase: "downloading", progress: 0, failure: null, dismissed: false });
    let path: string;
    try {
      const known = release.apk.size ?? 0;
      path = await this.installer.download(where.uri, where.headers, release.apk.name, (written, total) => {
        const size = total > 0 ? total : known;
        this.set({ progress: size > 0 ? Math.min(1, written / size) : -1 });
      });
    } catch {
      this.set({ phase: "failed", failure: "download" });
      return;
    }
    const apk = this.installer.archive(path);
    const failure: UpdateFailure | null = !apk
      ? "download"
      : apk.package !== installed.package
        ? "package"
        : apk.code <= installed.code
          ? "older"
          : !apk.sameSigner
            ? "signer"
            : null;
    if (failure) {
      this.set({ phase: "failed", failure });
      return;
    }
    this.path = path;
    this.handOver();
  }

  /** Opens Android's page where the app may be allowed to install updates. */
  allow() {
    this.installer.openInstallSettings();
  }

  /** The app came back to the front: carry on after Android's settings, and check when due if a hub answers. */
  foreground(online: boolean) {
    if (this.state.phase === "allow" && this.installer.canInstall()) this.handOver();
    if (online) void this.check();
  }

  private handOver() {
    if (!this.path) return;
    if (!this.installer.canInstall()) {
      this.set({ phase: "allow" });
      return;
    }
    this.set(this.installer.install(this.path) ? { phase: "ready", failure: null } : { phase: "failed", failure: "install" });
  }
}
