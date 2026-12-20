/** The practice settings as the hub tells them (GET /v1/coach/settings), with what each can be. */

export type Choice<T> = { value: T; name: string };
export type PracticeSettings = {
  language: { value: string; options: Choice<string>[] };
  level: { value: number; max: number; samples: string[] };
  /** 0 is open ended. */
  length: { value: number; options: number[] };
  kinds: { value: string[]; options: Choice<string>[] };
  coach: boolean;
  mix: boolean;
};
export type SettingsChange = Partial<{ language: string; level: number; length: number; kinds: string[]; coach: boolean; mix: boolean }>;

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : null);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const int = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? Math.round(v) : null);
const list = (v: unknown) => (Array.isArray(v) ? v : []);

export function readPracticeSettings(v: unknown): PracticeSettings | null {
  const x = obj(v);
  if (!x) return null;
  const language = obj(x.language);
  const level = obj(x.level);
  const length = obj(x.length);
  const kinds = obj(x.kinds);
  const languages = list(language?.options).map(obj).flatMap((o) => (o && str(o.code) ? [{ value: str(o.code), name: str(o.name) || str(o.code) }] : []));
  const kindOptions = list(kinds?.options).map(obj).flatMap((o) => (o && str(o.id) ? [{ value: str(o.id), name: str(o.name) || str(o.id) }] : []));
  const max = Math.max(0, int(level?.max) ?? 0);
  const lengths = list(length?.options).flatMap((n) => (int(n) != null && int(n)! >= 0 ? [int(n)!] : []));
  return {
    language: { value: str(language?.value), options: languages },
    level: { value: Math.min(max, Math.max(0, int(level?.value) ?? 0)), max, samples: list(level?.samples).map(str) },
    length: { value: Math.max(0, int(length?.value) ?? 0), options: lengths },
    kinds: { value: list(kinds?.value).map(str).filter(Boolean), options: kindOptions },
    coach: x.coach === true,
    mix: x.mix === true,
  };
}

/** The settings with a change made, as the page shows them before the hub answers. */
export function withChange(now: PracticeSettings, change: SettingsChange): PracticeSettings {
  return {
    ...now,
    language: change.language != null ? { ...now.language, value: change.language } : now.language,
    level: change.level != null ? { ...now.level, value: change.level } : now.level,
    length: change.length != null ? { ...now.length, value: change.length } : now.length,
    kinds: change.kinds ? { ...now.kinds, value: change.kinds } : now.kinds,
    coach: change.coach ?? now.coach,
    mix: change.mix ?? now.mix,
  };
}

/** The kinds after one is tapped: on goes off, off goes on, and the last one left stays, since a session needs a kind. */
export function toggleKind(kinds: string[], id: string, order: string[]): string[] {
  if (kinds.includes(id)) return kinds.length > 1 ? kinds.filter((k) => k !== id) : kinds;
  return order.filter((k) => k === id || kinds.includes(k));
}
