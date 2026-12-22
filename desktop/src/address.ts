import { parsePairLink } from "../../packages/hub/src/pair.ts";

export const HUB_PORT = 8755;

/** What he typed: the addresses it can mean, best first, and the page to open there. */
export type Asked = { tries: string[]; path: string };

export const APP_PATH = "/app/";

const origin = (text: string): string | null => {
  try {
    const url = new URL(text);
    return /^https?:$/.test(url.protocol) && url.hostname && !url.username && !url.password ? url.origin : null;
  } catch {
    return null;
  }
};

/** Reads an address, a bare name or a pairing link. Null when it is none of them. */
export function readAddress(input: string): Asked | null {
  const text = input.trim();
  if (!text || /\s/.test(text)) return null;
  const link = /^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? parsePairLink(text) : null;
  if (link) {
    const at = link.host && origin(link.host);
    return at ? { tries: [at], path: `${APP_PATH}?code=${link.code}` } : null;
  }
  if (/^https?:\/\//i.test(text)) {
    const at = origin(text);
    return at ? { tries: [at], path: APP_PATH } : null;
  }
  if (/^[a-z][a-z0-9+.-]*:(?!\d)/i.test(text)) return null;
  const host = text.replace(/\/.*$/, "");
  const secure = origin(`https://${host}`);
  const plain = origin(`http://${host}`);
  if (!secure || !plain) return null;
  const port = new URL(plain).port || (/:80$/.test(host) ? "80" : "");
  return { tries: port ? [plain, secure] : [secure, `${plain}:${HUB_PORT}`, plain], path: APP_PATH };
}

export const loopback = (at: string): boolean => {
  const { hostname } = new URL(at);
  return hostname === "localhost" || hostname === "[::1]" || /^127(?:\.\d+){3}$/.test(hostname);
};

export type Health = { ok: boolean; standby: boolean };

/** Whether what answers at this address is a Diablo hub. */
export async function askHub(at: string, get: typeof fetch, ms = 6000): Promise<Health> {
  try {
    const res = await get(`${at}/v1/health`, { cache: "no-store", credentials: "omit", redirect: "error", signal: AbortSignal.timeout(ms) });
    const body = (await res.json()) as { ok?: unknown; role?: unknown };
    return { ok: res.ok && body.ok === true && typeof body.role === "string", standby: body.role === "standby" };
  } catch {
    return { ok: false, standby: false };
  }
}

/** Whether a hub answers there and has the web app to show. */
export async function serves(at: string, get: typeof fetch): Promise<boolean> {
  if (!(await askHub(at, get)).ok) return false;
  try {
    return (await get(at + APP_PATH, { method: "HEAD", cache: "no-store", credentials: "omit", signal: AbortSignal.timeout(6000) })).ok;
  } catch {
    return false;
  }
}

export async function firstHub(tries: string[], get: typeof fetch): Promise<string | null> {
  const answers = tries.map((at) => askHub(at, get));
  for (const [i, answer] of answers.entries()) if ((await answer).ok) return tries[i]!;
  return null;
}
