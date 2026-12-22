import type { SettingRow } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { W } from "./words";

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="nod-card set-card">
      {title ? <h2>{title}</h2> : null}
      {children}
    </section>
  );
}

export function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="set-line">
      <span className="set-label">{label}</span>
      <div className="set-control">{children}</div>
    </div>
  );
}

export function Switch({ label, on, onFlip }: { label: string; on: boolean; onFlip: () => void }) {
  return (
    <button type="button" className={`toggle set-line set-switch ${on ? "on" : ""}`} role="switch" aria-checked={on} onClick={onFlip}>
      <span className="set-label">{label}</span>
      <span className="knob" aria-hidden />
    </button>
  );
}

function Choice({ row, onSave }: { row: SettingRow; onSave: (value: string) => void }) {
  const shown = row.options.filter((o) => o.ready || o.value === row.value);
  const known = shown.some((o) => o.value === row.value);
  return (
    <Line label={row.label}>
      <select className="set-select" aria-label={row.label} value={String(row.value)} onChange={(e) => onSave(e.target.value)}>
        {known ? null : <option value={String(row.value)}>{String(row.value)}</option>}
        {shown.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </Line>
  );
}

function Amount({ row, onSave }: { row: SettingRow; onSave: (value: string) => void }) {
  const now = Number(row.value);
  const step = row.step ?? 1;
  const low = row.low ?? 0;
  const high = row.high ?? Infinity;
  const move = (by: number) => onSave(String(Math.min(high, Math.max(low, Math.round((now + by) * 100) / 100))));
  return (
    <Line label={row.label}>
      <div className="set-steps">
        <button type="button" className="icon-btn" aria-label={`${row.label}: ${W.less}`} title={W.less} disabled={now <= low} onClick={() => move(-step)}>
          <Icon name="minus" size={14} />
        </button>
        <output>
          {now}
          {row.unit ? ` ${row.unit}` : ""}
        </output>
        <button type="button" className="icon-btn" aria-label={`${row.label}: ${W.more}`} title={W.more} disabled={now >= high} onClick={() => move(step)}>
          <Icon name="add" size={14} />
        </button>
      </div>
    </Line>
  );
}

const padded = (time: string) => time.trim().padStart(5, "0");

function Times({ row, onSave }: { row: SettingRow; onSave: (value: string) => void }) {
  const [typed, setTyped] = useState<string[] | null>(null);
  const stored = String(row.value).split("-").map(padded);
  const [from = "", to = ""] = typed ?? stored;
  // Every digit is a change, so a time is saved once he is done with the field.
  const save = () => {
    if (typed && from && to && typed.join("-") !== stored.join("-")) onSave(`${from}-${to}`);
    setTyped(null);
  };
  const done = { onBlur: save, onKeyDown: (e: KeyboardEvent) => e.key === "Enter" && save() };
  return (
    <Line label={row.label}>
      <div className="set-times">
        <input className="input" type="time" aria-label={`${row.label}: ${W.from}`} value={from} onChange={(e) => setTyped([e.target.value, to])} {...done} />
        <Icon name="send" size={13} />
        <input className="input" type="time" aria-label={`${row.label}: ${W.to}`} value={to} onChange={(e) => setTyped([from, e.target.value])} {...done} />
      </div>
    </Line>
  );
}

/** One setting as the hub describes it. */
export function Setting({ row, onSave }: { row: SettingRow; onSave: (value: string) => void }) {
  if (row.type === "switch") return <Switch label={row.label} on={row.value === true} onFlip={() => onSave(row.value === true ? "off" : "on")} />;
  if (row.type === "choice") return <Choice row={row} onSave={onSave} />;
  if (row.type === "number") return <Amount row={row} onSave={onSave} />;
  if (row.type === "times") return <Times row={row} onSave={onSave} />;
  return null;
}

/** The hub's settings, and a save that shows at once and goes back when the hub refuses it. */
export function useSettings() {
  const { hub } = useHub();
  const toast = useToast();
  const [rows, setRows] = useState<SettingRow[] | null>(null);
  const [groups, setGroups] = useState<{ id: string; label: string }[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    hub.settingsInfo().then(
      (info) => {
        setRows(info.settings);
        setGroups(info.groups);
        setError("");
      },
      (e) => setError(errorText(e)),
    );
  }, [hub]);
  useEffect(load, [load]);

  /** The last save of each setting. The next one waits for it, and only the newest answer is shown. */
  const saving = useRef(new Map<string, Promise<unknown>>());
  const save = useCallback(
    async (row: SettingRow, value: string) => {
      const put = (next: SettingRow) => setRows((all) => (all ?? []).map((r) => (r.key === row.key ? next : r)));
      put({ ...row, value: row.type === "switch" ? value === "on" : value });
      const before = saving.current.get(row.key) ?? Promise.resolve();
      const mine = before.catch(() => undefined).then(() => hub.saveSetting(row.key, value));
      saving.current.set(row.key, mine);
      const newest = () => saving.current.get(row.key) === mine;
      try {
        const next = await mine;
        if (newest()) put(next);
      } catch (e) {
        if (newest()) load();
        toast(errorText(e), "fail");
      }
    },
    [hub, toast, load],
  );
  return { rows, groups, error, load, save };
}

export function Failed({ error, onRetry }: { error: string; onRetry: () => void }) {
  return (
    <div className="empty-card" role="alert">
      <strong>{error}</strong>
      <button type="button" className="button" onClick={onRetry}>
        {W.retry}
      </button>
    </div>
  );
}
