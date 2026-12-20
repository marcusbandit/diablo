import { describe, expect, test } from "bun:test";

import type { AppRelease } from "../src/engine/wire";
import { CHECK_EVERY_MS, compareVersions, isNewer, RETRY_MS, Updater, type Archive, type Build, type Installer } from "../src/update";

const PKG = "com.example.app";
const INSTALLED: Build = { package: PKG, name: "0.13.0", code: 27 };

const release = (version: string): AppRelease => ({
  tag: `app-v${version}`,
  version,
  name: `App ${version}`,
  notes: "",
  published: null,
  apk: { name: `app-${version}.apk`, size: 4 },
  changes: [],
});

function setup(opts: { answer?: { release: AppRelease | null } | null; archive?: Archive | null; canInstall?: boolean; download?: () => Promise<string> } = {}) {
  let clock = 1_000_000;
  const calls = { release: 0, installs: [] as string[], settings: 0, downloads: [] as string[] };
  let canInstall = opts.canInstall ?? true;
  const installer: Installer = {
    available: true,
    installed: () => INSTALLED,
    download: async (uri, _headers, name, onProgress) => {
      calls.downloads.push(uri);
      onProgress(2, 4);
      onProgress(3, -1);
      if (opts.download) return opts.download();
      return `file:///cache/updates/${name}`;
    },
    archive: () => (opts.archive === undefined ? { package: PKG, name: "0.14.0", code: 28, sameSigner: true } : opts.archive),
    canInstall: () => canInstall,
    openInstallSettings: () => {
      calls.settings++;
      return true;
    },
    install: (path) => {
      calls.installs.push(path);
      return true;
    },
  };
  const u = new Updater(
    installer,
    {
      release: async () => {
        calls.release++;
        return opts.answer === undefined ? { release: release("0.14.0") } : opts.answer;
      },
      apk: (tag) => ({ uri: `http://hub.example/v1/app/apk/${tag}`, headers: { "X-Diablo-Token": "t" } }),
    },
    () => clock,
  );
  return {
    u,
    calls,
    tick: (ms: number) => (clock += ms),
    allowInstalls: () => (canInstall = true),
  };
}

describe("versions", () => {
  test("semver order, prereleases before their release", () => {
    const chain = ["0.9.2", "0.12.0", "0.13.0-rc.1", "0.13.0-rc.2", "0.13.0", "0.13.1", "1.0.0"];
    for (let i = 1; i < chain.length; i++) expect(compareVersions(chain[i - 1], chain[i])!).toBeLessThan(0);
    expect(compareVersions("0.13.0", "0.13.0")).toBe(0);
  });

  test("only a strictly newer version is offered", () => {
    expect(isNewer("0.14.0", "0.13.0")).toBe(true);
    expect(isNewer("0.13.0", "0.13.0")).toBe(false);
    expect(isNewer("0.9.2", "0.13.0")).toBe(false);
    expect(isNewer("0.12.10", "0.13.0")).toBe(false);
    expect(isNewer("next", "0.13.0")).toBe(false);
    expect(isNewer("0.14.0", "weird")).toBe(false);
  });
});

describe("checking", () => {
  test("a newer release is offered", async () => {
    const { u } = setup();
    await u.check();
    expect(u.state.phase).toBe("available");
    expect(u.state.release?.version).toBe("0.14.0");
  });

  test("the same or an older release is not", async () => {
    for (const v of ["0.13.0", "0.12.0", "0.9.2"]) {
      const { u } = setup({ answer: { release: release(v) } });
      await u.check();
      expect(u.state.phase).toBe("current");
      expect(u.state.release).toBeNull();
    }
  });

  test("checks on return to the front wait a few hours; Check for updates does not", async () => {
    const { u, calls, tick } = setup();
    await u.check();
    u.foreground(true);
    expect(calls.release).toBe(1);
    await u.check(true);
    expect(calls.release).toBe(2);
    tick(CHECK_EVERY_MS);
    u.foreground(true);
    await Promise.resolve();
    expect(calls.release).toBe(3);
  });

  test("returning to the front before a hub answers does not count as a try", async () => {
    const { u, calls } = setup();
    u.foreground(false);
    expect(calls.release).toBe(0);
    expect(u.due()).toBe(true);
    await u.check();
    expect(u.state.phase).toBe("available");
  });

  test("no hub answering waits a few minutes before asking again", async () => {
    const { u, calls, tick } = setup({ answer: null });
    await u.check();
    expect(u.state.phase).toBe("offline");
    expect(u.due()).toBe(false);
    tick(RETRY_MS);
    expect(u.due()).toBe(true);
    await u.check();
    expect(calls.release).toBe(2);
  });

  test("Later puts it away for this run only", async () => {
    const { u } = setup();
    await u.check();
    u.dismiss();
    expect(u.state.dismissed).toBe(true);
    const fresh = setup().u;
    await fresh.check();
    expect(fresh.state.dismissed).toBe(false);
  });
});

describe("updating", () => {
  test("downloads from the hub and hands the APK to Android", async () => {
    const { u, calls } = setup();
    await u.check();
    const seen: number[] = [];
    u.subscribe(() => u.state.phase === "downloading" && seen.push(u.state.progress));
    await u.update();
    expect(calls.downloads).toEqual(["http://hub.example/v1/app/apk/app-v0.14.0"]);
    expect(seen).toContain(0.5);
    expect(seen).toContain(0.75);
    expect(calls.installs).toEqual(["file:///cache/updates/app-0.14.0.apk"]);
    expect(u.state.phase).toBe("ready");
    await u.update();
    expect(calls.downloads.length).toBe(1);
    expect(calls.installs.length).toBe(2);
  });

  test("a build whose version code is not higher is never installed", async () => {
    const { u, calls } = setup({ archive: { package: PKG, name: "0.14.0", code: 27, sameSigner: true } });
    await u.check();
    await u.update();
    expect(u.state.phase).toBe("failed");
    expect(u.state.failure).toBe("older");
    expect(calls.installs).toEqual([]);
  });

  test("another key or another app is refused before Android sees it", async () => {
    for (const [archive, failure] of [
      [{ package: PKG, name: "0.14.0", code: 28, sameSigner: false }, "signer"],
      [{ package: "com.example.other", name: "0.14.0", code: 28, sameSigner: true }, "package"],
      [null, "download"],
    ] as const) {
      const { u, calls } = setup({ archive });
      await u.check();
      await u.update();
      expect(u.state.failure).toBe(failure);
      expect(calls.installs).toEqual([]);
    }
  });

  test("a failed download can be tried again", async () => {
    let fail = true;
    const { u, calls } = setup({ download: async () => (fail ? Promise.reject(new Error("dropped")) : "file:///cache/updates/app-0.14.0.apk") });
    await u.check();
    await u.update();
    expect(u.state.failure).toBe("download");
    fail = false;
    await u.update();
    expect(u.state.phase).toBe("ready");
    expect(calls.installs.length).toBe(1);
  });

  test("after the installer opened, Check for updates still asks, and a newer release starts over", async () => {
    let offer = release("0.14.0");
    const { u, calls } = setup();
    (u as unknown as { source: { release: () => Promise<{ release: AppRelease }> } }).source.release = async () => {
      calls.release++;
      return { release: offer };
    };
    await u.check();
    await u.update();
    expect(u.state.phase).toBe("ready");
    expect(u.due()).toBe(false);
    await u.check(true);
    expect(u.state.phase).toBe("ready");
    offer = release("0.15.0");
    await u.check(true);
    expect(u.state.phase).toBe("available");
    expect(u.state.release?.version).toBe("0.15.0");
  });

  test("a refusal for good stays until another build comes", async () => {
    const { u, tick } = setup({ archive: { package: PKG, name: "0.14.0", code: 28, sameSigner: false } });
    await u.check();
    await u.update();
    expect(u.state.failure).toBe("signer");
    tick(CHECK_EVERY_MS);
    await u.check();
    expect(u.state.phase).toBe("failed");
    expect(u.state.failure).toBe("signer");
  });

  test("a hub that answers nothing new keeps an offer from before", async () => {
    const { u } = setup();
    await u.check();
    (u as unknown as { source: { release: () => Promise<null> } }).source.release = async () => null;
    await u.check(true);
    expect(u.state.phase).toBe("available");
  });

  test("Android's yes first, then the installer opens on return", async () => {
    const { u, calls, allowInstalls } = setup({ canInstall: false });
    await u.check();
    await u.update();
    expect(u.state.phase).toBe("allow");
    u.allow();
    expect(calls.settings).toBe(1);
    u.foreground(true);
    expect(u.state.phase).toBe("allow");
    allowInstalls();
    u.foreground(true);
    expect(u.state.phase).toBe("ready");
    expect(calls.installs.length).toBe(1);
  });
});
