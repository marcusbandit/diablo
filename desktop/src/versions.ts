export const TAG = "desktop-app-v";

const parts = (version: string) => /^(\d+)\.(\d+)\.(\d+)$/.exec(version)?.slice(1).map(Number) ?? null;

export function newer(a: string, b: string): boolean {
  const [x, y] = [parts(a), parts(b)];
  if (!x || !y) return false;
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i]! > y[i]!;
  return false;
}

/** The newest version of the app that is out, when it is newer than this one. */
export async function newestAfter(version: string, repo: string, get: typeof fetch, api = "https://api.github.com"): Promise<string | null> {
  const read = async (path: string) => {
    const res = await get(`${api}/repos/${repo}/${path}`, { headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(20_000) });
    return res.ok ? ((await res.json()) as unknown) : null;
  };
  const refs = await read(`git/matching-refs/tags/${TAG}`);
  if (!Array.isArray(refs)) return null;
  const versions = refs
    .map((r: { ref?: unknown }) => String(r?.ref ?? "").replace(`refs/tags/${TAG}`, ""))
    .filter((v) => newer(v, version))
    .sort((a, b) => (newer(a, b) ? -1 : 1));
  for (const v of versions.slice(0, 3)) {
    const release = (await read(`releases/tags/${TAG}${v}`)) as { draft?: boolean; assets?: unknown[] } | null;
    if (release && !release.draft && release.assets?.length) return v;
  }
  return null;
}

export const releasePage = (repo: string, version: string) => `https://github.com/${repo}/releases/tag/${TAG}${version}`;
export const releaseFiles = (repo: string, version: string) => `https://github.com/${repo}/releases/download/${TAG}${version}`;
