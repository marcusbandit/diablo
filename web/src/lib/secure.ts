/** This page at the hub's https address, or null where there is nothing to gain or nowhere to go. */
export function secureAddress(secure: boolean, https: string | undefined, path: string): string | null {
  if (secure || !https) return null;
  try {
    const at = new URL(path, https);
    return at.protocol === "https:" && at.origin === new URL(https).origin ? at.href : null;
  } catch {
    return null;
  }
}

/** Whether a hub answers at this address. */
export async function hubAnswers(https: string, get: typeof fetch = fetch): Promise<boolean> {
  try {
    const res = await get(`${https}/v1/health`, { cache: "no-store", credentials: "omit", signal: AbortSignal.timeout(8000) });
    return res.ok && (await res.json()).ok === true;
  } catch {
    return false;
  }
}
