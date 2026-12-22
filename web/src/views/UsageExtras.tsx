import type { UsageFigure, UsageSetup } from "@diablo/hub";
import { type FormEvent, useState } from "react";
import { fullDate } from "../lib/format";
import { routeHash } from "../lib/route";
import { W } from "./settings/words";

export function parseLeft(text: string): number | null {
  const t = text.trim();
  const plain = /^\d{1,3}([ ,.]\d{3})+$/.test(t) ? t.replace(/[ ,.]/g, "") : t.replace(",", ".");
  return /^\d+(\.\d+)?$/.test(plain) ? Number(plain) : null;
}

export function SetupNotice({ problem, onCheck }: { problem: UsageSetup; onCheck: () => Promise<boolean> }) {
  const [checking, setChecking] = useState(false);
  const [failed, setFailed] = useState(false);
  const check = () => {
    setChecking(true);
    setFailed(false);
    void onCheck().then((ok) => {
      setChecking(false);
      setFailed(!ok);
    });
  };
  const again = (
    <button type="button" className="button small" onClick={check} disabled={checking}>
      Check again
    </button>
  );
  if (!problem.steps.length) {
    return (
      <div className="usage-setup">
        <p className="usage-setup-message">{problem.message}</p>
        <div className="usage-actions">{again}</div>
        {failed ? <p className="usage-setup-message">Couldn't reach Diablo. Try again in a moment.</p> : null}
      </div>
    );
  }
  return (
    <details className="usage-setup">
      <summary className="usage-setup-message" title="How to fix this">
        {problem.message}
      </summary>
      <ol>
        {problem.steps.map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
      <div className="usage-actions">
        {problem.link ? (
          <a className="button small primary" href={problem.link.url} target="_blank" rel="noreferrer">
            {problem.link.label}
          </a>
        ) : null}
        <a className="button small" href={routeHash({ view: "settings", section: "keys" })}>
          {W.keys}
        </a>
        {again}
      </div>
      {failed ? <p className="usage-setup-message">Couldn't reach Diablo. Try again in a moment.</p> : null}
    </details>
  );
}

export function LeftControl({ figure, name, onSave }: { figure: UsageFigure; name: string; onSave: (value: number | null) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const amount = figure.left === null || figure.live ? "" : `${Math.round(figure.left).toLocaleString("en-GB")} ${figure.unit} left. `;
  const basis = figure.live ? `Live from ${name}` : figure.left === null ? "" : figure.since ? `Estimated since ${fullDate(figure.since)}` : "Estimated";
  const send = (value: number | null) => {
    setBusy(true);
    setError("");
    void onSave(value).then((ok) => {
      setBusy(false);
      if (ok) setOpen(false);
      else setError("Could not save");
    });
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    const value = parseLeft(text);
    if (value === null) setError("Enter a number of 0 or more");
    else send(value);
  };

  return (
    <div className="usage-left">
      <div className="usage-actions">
        <span className="usage-basis">{amount + basis}</span>
        {figure.editable && !open ? (
          <button
            type="button"
            className="button small"
            onClick={() => {
              setText("");
              setError("");
              setOpen(true);
            }}
          >
            Set balance
          </button>
        ) : null}
      </div>
      {figure.editable && open ? (
        <form onSubmit={save} onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
          <label>
            Amount left (characters)
            <input className="input" inputMode="numeric" autoFocus value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          {error ? <p className="usage-setup-message">{error}</p> : null}
          <div className="usage-actions">
            <button type="submit" className="button small primary" disabled={busy}>
              Save
            </button>
            {figure.set ? (
              <button type="button" className="button small" disabled={busy} onClick={() => send(null)}>
                Clear
              </button>
            ) : null}
            <button type="button" className="button small" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      ) : null}
    </div>
  );
}
