import type { KeyRow } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Card, Failed } from "./rows";
import { W } from "./words";

const GROUPS: [KeyRow["group"], string][] = [
  ["models", W.modelKeys],
  ["voice", W.voiceKeys],
  ["usage", W.usageKeys],
];

/** What is typed here lives only in this form and is gone when it closes. */
function KeyForm({
  row,
  onSave,
  onRemove,
  onClose,
}: {
  row: KeyRow | null;
  onSave: (id: string, typed: { key?: string; address?: string }) => Promise<string>;
  onRemove?: () => Promise<string>;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState(row?.address ?? "");
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const moves = !row || row.can_move;
  const moved = moves && address.trim() !== (row?.address ?? "");
  const id = row?.id ?? name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const ready = !!id && (moves ? !!address.trim() && (!!key.trim() || moved || !!row?.keyless) : !!key.trim());

  const run = async (call: () => Promise<string>) => {
    setBusy(true);
    setError("");
    const problem = await call();
    if (problem) {
      setError(problem);
      setBusy(false);
      setAsking(false);
    }
  };

  return (
    <form
      className="set-form"
      autoComplete="off"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready && !busy) void run(() => onSave(id, { key: key.trim(), ...(moved ? { address: address.trim() } : {}) }));
      }}
    >
      {row ? null : <input className="input" value={name} placeholder={W.serverName} aria-label={W.serverName} maxLength={24} autoFocus onChange={(e) => setName(e.target.value)} />}
      {moves ? <input className="input mono" type="url" value={address} placeholder="https://api.example.com/v1" aria-label={W.address} onChange={(e) => setAddress(e.target.value)} /> : null}
      <input
        className="input mono"
        type="password"
        autoComplete="new-password"
        data-1p-ignore
        value={key}
        placeholder={row?.set ? W.newKey : W.key}
        aria-label={row?.set ? W.newKey : W.key}
        autoFocus={!!row}
        onChange={(e) => setKey(e.target.value)}
      />
      {error ? (
        <div className="set-form-error" role="alert">
          {error}
        </div>
      ) : null}
      {asking && row && onRemove ? (
        <div className="buttons">
          <span className="set-sure">{W.sure(row.name)}</span>
          <button type="button" className="button danger small" disabled={busy} onClick={() => void run(onRemove)}>
            {W.remove}
          </button>
          <button type="button" className="button small" onClick={() => setAsking(false)}>
            {W.keep}
          </button>
        </div>
      ) : (
        <div className="buttons">
          <button type="submit" className="button primary small" disabled={!ready || busy}>
            {busy ? W.checking : W.check}
          </button>
          {row?.page ? (
            <a className="button small" href={row.page} target="_blank" rel="noreferrer">
              {W.getKey}
              <Icon name="open" size={13} />
            </a>
          ) : null}
          <button type="button" className="button small" onClick={onClose}>
            {W.cancel}
          </button>
          {row && onRemove && (row.set || row.can_remove) ? (
            <button type="button" className="button danger-soft small set-remove" onClick={() => setAsking(true)}>
              {W.remove}
            </button>
          ) : null}
        </div>
      )}
    </form>
  );
}

export function KeySettings() {
  const { hub } = useHub();
  const toast = useToast();
  const [rows, setRows] = useState<KeyRow[] | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const load = useCallback(() => {
    hub.keys().then(
      (k) => {
        setRows(k);
        setError("");
      },
      (e) => setError(errorText(e)),
    );
  }, [hub]);
  useEffect(load, [load]);

  const done = (next: KeyRow[], words: string) => {
    setRows(next);
    setOpen(null);
    toast(words);
    return "";
  };
  const save = async (id: string, typed: { key?: string; address?: string }) => {
    try {
      const next = await hub.saveKey(id, typed);
      const name = next.find((r) => r.id === id)?.name ?? id;
      return done(next, typed.key ? W.works(name) : W.connected(name));
    } catch (e) {
      return errorText(e);
    }
  };
  const remove = async (row: KeyRow) => {
    try {
      return done(await hub.removeKey(row.id), W.removed(row.name));
    } catch (e) {
      return errorText(e);
    }
  };

  if (!rows) return error ? <Failed error={error} onRetry={load} /> : null;
  return (
    <>
      {GROUPS.map(([group, title]) => (
        <Card key={group} title={title}>
          {rows
            .filter((r) => r.group === group)
            .map((row) => (
              <div key={row.id} className="set-key">
                <div className="set-line">
                  <span className="set-label">{row.name}</span>
                  <div className="set-control">
                    <span className={`set-state ${row.set ? "ok" : ""}`}>{row.set ? W.isSet : row.keyless ? W.noKeyNeeded : W.noKey}</span>
                    {open === row.id ? null : (
                      <button type="button" className="button small" aria-label={`${row.name}: ${row.set || row.keyless ? W.change : W.add}`} onClick={() => setOpen(row.id)}>
                        {row.set || row.keyless ? W.change : W.add}
                      </button>
                    )}
                  </div>
                </div>
                {open === row.id ? <KeyForm row={row} onSave={save} onRemove={() => remove(row)} onClose={() => setOpen(null)} /> : null}
              </div>
            ))}
          {group !== "models" ? null : open === "new" ? (
            <KeyForm row={null} onSave={save} onClose={() => setOpen(null)} />
          ) : (
            <div className="buttons">
              <button type="button" className="button small" onClick={() => setOpen("new")}>
                <Icon name="add" size={13} />
                {W.addServer}
              </button>
            </div>
          )}
        </Card>
      ))}
    </>
  );
}
