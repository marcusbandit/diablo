import { execFile } from "node:child_process";
import { askHub, HUB_PORT } from "./address.ts";

const TAILSCALE = {
  darwin: ["/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/opt/homebrew/bin/tailscale", "/usr/local/bin/tailscale"],
  win32: ["C:\\Program Files\\Tailscale\\tailscale.exe"],
  linux: ["/usr/bin/tailscale", "/usr/local/bin/tailscale", "/usr/sbin/tailscale"],
} as Record<string, string[]>;

const MOST = 60;

/** The machines on his tailnet that are on, this one first, from `tailscale status --json`. */
export function namesIn(status: string): string[] {
  type Node = { DNSName?: unknown; Online?: unknown };
  let read: { Self?: Node; Peer?: Record<string, Node> | null };
  try {
    read = JSON.parse(status) ?? {};
  } catch {
    return [];
  }
  const nodes = [{ ...read.Self, Online: true }, ...Object.values(read.Peer ?? {})];
  const names = nodes.flatMap((n) => (n.Online === true && typeof n.DNSName === "string" && /^[a-z0-9.-]+$/i.test(n.DNSName) ? [n.DNSName.replace(/\.$/, "")] : []));
  return [...new Set(names)].filter(Boolean).slice(0, MOST);
}

const run = (file: string) =>
  new Promise<string>((done) => {
    execFile(file, ["status", "--json"], { timeout: 5000, maxBuffer: 8 << 20, windowsHide: true, env: { ...process.env, TAILSCALE_BE_CLI: "1" } }, (err, out) => done(err ? "" : out));
  });

export type Found = { name: string; url: string };

/** Asks every machine on the tailnet whether it is a hub. A standby counts only when nothing else answers. */
export async function findHubs(get: typeof fetch, platform: string = process.platform, status = run): Promise<Found[]> {
  let names: string[] = [];
  for (const file of TAILSCALE[platform] ?? []) {
    names = namesIn(await status(file));
    if (names.length) break;
  }
  const asked = await Promise.all(
    names.map(async (name) => {
      const urls = [`https://${name}`, `http://${name}:${HUB_PORT}`];
      const answers = await Promise.all(urls.map((url) => askHub(url, get, 4000)));
      const at = answers.findIndex((a) => a.ok);
      return at < 0 ? null : { name: name.split(".")[0]!, url: urls[at]!, standby: answers[at]!.standby };
    }),
  );
  const hubs = asked.filter((h) => h !== null);
  const main = hubs.filter((h) => !h.standby);
  return (main.length ? main : hubs).map(({ name, url }) => ({ name, url }));
}
