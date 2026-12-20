export function clipCache(make: (text: string, persona: string | null) => Promise<ArrayBuffer | null>, most = 20) {
  const kept = new Map<string, Promise<ArrayBuffer | null>>();
  return (text: string, persona: string | null): Promise<ArrayBuffer | null> => {
    const words = text.replace(/\s+/g, " ").trim();
    const key = JSON.stringify([persona, words]);
    const found = kept.get(key);
    kept.delete(key);
    const clip =
      found ??
      make(words, persona)
        .catch(() => null)
        .then((wav) => {
          if (!wav && kept.get(key) === clip) kept.delete(key);
          return wav;
        });
    kept.set(key, clip);
    if (kept.size > most) kept.delete(kept.keys().next().value!);
    return clip;
  };
}
