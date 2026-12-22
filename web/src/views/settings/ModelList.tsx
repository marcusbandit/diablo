import type { Hub, ModelInfo } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { errorText, useHub } from "../../lib/hub";
import { Icon } from "../../ui/Icon";
import { LEVELS, W } from "./words";

/** Lists already read in this visit, shown at once while the hub is asked again. */
const held = new Map<string, ModelInfo[]>();
/** The lists being read now, so a page full of menus asks the hub once. */
const asked = new Map<string, Promise<ModelInfo[]>>();
const SEARCH_FROM = 12;
const SHOWN = 60;

function read(hub: Hub, from: string): Promise<ModelInfo[]> {
  const running = asked.get(from);
  if (running) return running;
  const call = hub.brainModels(from).finally(() => asked.delete(from));
  asked.set(from, call);
  return call;
}

export function useModels(from: string): { models: ModelInfo[] | null; error: string; retry: () => void } {
  const { hub } = useHub();
  const [last, setLast] = useState<{ from: string; models: ModelInfo[] | null; error: string }>({ from, models: held.get(from) ?? null, error: "" });
  const wanted = useRef(from);
  wanted.current = from;

  const load = useCallback(() => {
    setLast({ from, models: held.get(from) ?? null, error: "" });
    read(hub, from).then(
      (models) => {
        held.set(from, models);
        if (wanted.current === from) setLast({ from, models, error: "" });
      },
      (e) => wanted.current === from && setLast((r) => ({ ...r, error: errorText(e) })),
    );
  }, [hub, from]);

  useEffect(load, [load]);
  const mine = last.from === from;
  return { models: mine ? last.models : (held.get(from) ?? null), error: mine ? last.error : "", retry: load };
}

export function Levels({ levels, value, disabled, onPick }: { levels: string[]; value: string | null; disabled?: boolean; onPick: (level: string) => void }) {
  return (
    <div className="set-levels" role="radiogroup" aria-label={W.level}>
      {levels.map((level) => (
        <button
          key={level}
          type="button"
          role="radio"
          aria-checked={level === value}
          className={`set-level ${level === value ? "on" : ""}`}
          aria-disabled={disabled}
          onClick={() => !disabled && level !== value && onPick(level)}
        >
          {LEVELS[level] ?? level}
        </button>
      ))}
    </div>
  );
}

/** A row that waits stays focusable, so a pick with the keyboard keeps its place in the list. */
function Row({ on, busy, disabled, onClick, children }: { on: boolean; busy: boolean; disabled: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" className={`set-model ${on ? "on" : ""}`} aria-pressed={on} aria-disabled={disabled} onClick={() => !disabled && onClick()}>
      <span className="set-model-name">{children}</span>
      {busy ? <span className="set-busy">{W.trying}</span> : on ? <Icon name="done" size={15} /> : null}
    </button>
  );
}

function step(e: KeyboardEvent<HTMLDivElement>) {
  // The menu sits inside the composer's form, so Enter in the search box would send the message.
  if (e.key === "Enter" && e.target instanceof HTMLInputElement) {
    e.preventDefault();
    if (e.target.value.trim()) e.currentTarget.querySelector<HTMLElement>(".set-model")?.click();
    return;
  }
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  const rows = Array.from(e.currentTarget.querySelectorAll<HTMLElement>("input, .set-model, .set-older"));
  const next = rows[rows.indexOf(document.activeElement as HTMLElement) + (e.key === "ArrowDown" ? 1 : -1)];
  if (!next) return;
  e.preventDefault();
  next.focus();
}

/** The models of one interface to pick from, after rows of the caller's own such as Auto. */
export function ModelList({
  from,
  value,
  extras = [],
  busy = null,
  onPick,
}: {
  from: string;
  value: string | null;
  extras?: { id: string; label: string; on: boolean; onPick: () => void }[];
  /** The id of the row being tried, while nothing else can be picked. */
  busy?: string | null;
  onPick: (model: ModelInfo) => void;
}) {
  const { models, error, retry } = useModels(from);
  const [query, setQuery] = useState("");
  const [older, setOlder] = useState(false);
  useEffect(() => {
    setQuery("");
    setOlder(false);
  }, [from]);

  const all = models ?? [];
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = all.filter((m) => words.every((w) => `${m.name} ${m.id}`.toLowerCase().includes(w)));
  const inUse = (m: ModelInfo) => m.id === value;
  const main = matches.filter((m) => words.length || !m.more || inUse(m));
  const rest = matches.filter((m) => !main.includes(m));
  // The one in use stays in sight on a list of hundreds.
  const shown = [...main.filter(inUse), ...main.filter((m) => !inUse(m))].slice(0, SHOWN);
  const rows = all.length > SEARCH_FROM ? shown : main;
  const model = (m: ModelInfo) => (
    <Row key={m.id} on={inUse(m)} busy={busy === m.id} disabled={busy !== null} onClick={() => !inUse(m) && onPick(m)}>
      {m.name}
    </Row>
  );

  return (
    <div className="set-models" onKeyDown={step}>
      {all.length > SEARCH_FROM ? (
        <div className="search-box">
          <Icon name="search" size={14} />
          <input className="input" type="search" value={query} placeholder={W.search} aria-label={W.search} onChange={(e) => setQuery(e.target.value)} />
        </div>
      ) : null}
      <div className="set-model-rows">
        {words.length
          ? null
          : extras.map((x) => (
              <Row key={x.id} on={x.on} busy={busy === x.id} disabled={busy !== null} onClick={() => !x.on && x.onPick()}>
                {x.label}
              </Row>
            ))}
        {rows.map(model)}
        {rest.length && !older ? (
          <button type="button" className="set-older" onClick={() => setOlder(true)}>
            {W.older}
            <Icon name="chevron" size={13} />
          </button>
        ) : (
          rest.map(model)
        )}
        {error ? (
          <div className="set-problem" role="alert">
            <span>{error}</span>
            <button type="button" className="button small" onClick={retry}>
              {W.retry}
            </button>
          </div>
        ) : models === null ? (
          <div className="set-quiet">{W.loading}</div>
        ) : !matches.length ? (
          <div className="set-quiet">{W.none}</div>
        ) : null}
      </div>
    </div>
  );
}
