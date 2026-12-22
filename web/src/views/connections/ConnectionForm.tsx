import type { Connection, ConnectionAuth, ConnectionChange } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { named, parted } from "./lists";
import { WORDS } from "./words";

const F = WORDS.form;

/** Adds a connection, or changes the one it is given. A key typed here lives only in this form. */
export function ConnectionForm({ connection, name: start, onClose, onSave }: { connection?: Connection; name: string; onClose: () => void; onSave: (work: () => Promise<Connection[]>) => Promise<Connection[]> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [kind, setKind] = useState<Connection["kind"]>(connection?.kind ?? "http");
  const [name, setName] = useState(start);
  const [url, setUrl] = useState(connection?.url ?? "");
  const [line, setLine] = useState("");
  const [auth, setAuth] = useState<ConnectionAuth>(connection?.auth ?? "none");
  const [header, setHeader] = useState(connection?.header ?? "");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const here = useRef(true);
  const first = useRef<HTMLInputElement>(null);
  const second = useRef<HTMLInputElement>(null);
  useEffect(() => {
    here.current = true;
    (start && !connection ? second : first).current?.focus();
    return () => {
      here.current = false;
    };
  }, [start, connection]);

  const program = kind === "stdio";
  const keeps = !!connection?.has_key && connection.auth === auth && connection.url === url.trim();
  const reach = connection && program ? true : program ? !!line.trim() : !!url.trim();
  const keyed = auth === "none" || (connection && program) || ((!!secret.trim() || keeps) && (auth === "bearer" || !!header.trim()));
  const ready = !!name.trim() && reach && !!keyed;
  const title = connection ? named(F.title_edit, connection.name) : F.title_new;
  const typed = (set: (value: string) => void) => (e: { target: { value: string } }) => {
    set(e.target.value);
    setProblem("");
  };

  const swap = (next: Connection["kind"]) => {
    setKind(next);
    setAuth("none");
    setHeader("");
    setSecret("");
    setProblem("");
  };

  const save = async () => {
    if (!ready || busy) return;
    const command = program && !connection ? parted(line) : [];
    if (!command) return setProblem(F.quote);
    const key = { auth, ...(auth === "header" ? { header: header.trim() } : {}), ...(secret.trim() ? { secret: secret.trim() } : {}) };
    const moved = !!connection && !program && (connection.url !== url.trim() || connection.auth !== auth || connection.header !== (auth === "header" ? header.trim() : "") || !!secret.trim());
    const change: ConnectionChange = { name: name.trim(), ...(moved ? { url: url.trim(), ...key } : {}) };
    setBusy(true);
    setProblem("");
    try {
      const found = await onSave(() => (connection ? hub.changeConnection(connection.id, change) : hub.addConnection({ name: name.trim(), ...(program ? { command } : { url: url.trim() }), ...key })));
      const made = found[found.length - 1];
      toast(connection ? WORDS.saved : named(made?.state === "waiting" ? WORDS.waits : WORDS.added, name.trim()));
      if (here.current) onClose();
    } catch (e) {
      if (!here.current) return toast(errorText(e), "fail");
      setProblem(errorText(e));
      setBusy(false);
    }
  };

  const auths = program ? F.auths_program : F.auths;
  return (
    <Modal label={title} className="plan-modal" onClose={() => (busy ? undefined : onClose())}>
      <form
        className="plan-form"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <header>
          <h2>{title}</h2>
          <button type="button" className="ghost" disabled={busy} onClick={onClose} aria-label={F.cancel} title={F.cancel}>
            <Icon name="close" size={16} />
          </button>
        </header>
        <div className="plan-body">
          {connection ? null : (
            <div className="pill-tabs plan-kinds" role="tablist">
              {(
                [
                  ["http", F.web],
                  ["stdio", F.program],
                ] as const
              ).map(([id, words]) => (
                <button key={id} type="button" role="tab" aria-selected={kind === id} disabled={busy} className={`pill-tab ${kind === id ? "on" : ""}`} onClick={() => swap(id)}>
                  {words}
                </button>
              ))}
            </div>
          )}
          <label className="plan-field wide">
            <span>{F.name}</span>
            <input ref={first} className="input" value={name} maxLength={40} disabled={busy} onChange={typed(setName)} />
          </label>
          {connection && program ? null : (
            <>
              <label className="plan-field wide">
                <span>{program ? F.command : F.address}</span>
                {program ? (
                  <input ref={second} className="input mono" value={line} placeholder="notes-server --folder notes" spellCheck={false} disabled={busy} onChange={typed(setLine)} />
                ) : (
                  <input ref={second} className="input mono" inputMode="url" value={url} placeholder="https://notes.example.com/mcp" spellCheck={false} disabled={busy} onChange={typed(setUrl)} />
                )}
              </label>
              <label className={`plan-field ${auth === "header" ? "" : "wide"}`}>
                <span>{F.auth}</span>
                <span className="plan-select">
                  <select className="input" value={auth} disabled={busy} onChange={typed((v) => setAuth(v as ConnectionAuth))}>
                    {Object.entries(auths).map(([id, words]) => (
                      <option key={id} value={id}>
                        {words}
                      </option>
                    ))}
                  </select>
                  <Icon name="chevron" size={14} />
                </span>
              </label>
              {auth === "header" ? (
                <label className="plan-field">
                  <span>{program ? F.variable : F.header}</span>
                  <input className="input mono" value={header} placeholder={program ? "NOTES_KEY" : "X-API-Key"} spellCheck={false} disabled={busy} onChange={typed(setHeader)} />
                </label>
              ) : null}
              {auth === "none" ? null : (
                <label className="plan-field wide">
                  <span>{keeps ? F.new_secret : F.secret}</span>
                  <input className="input mono" type="password" autoComplete="new-password" data-1p-ignore value={secret} disabled={busy} onChange={typed(setSecret)} />
                </label>
              )}
            </>
          )}
        </div>
        <footer>
          {problem ? (
            <span className="plan-problem" role="alert">
              {problem}
            </span>
          ) : null}
          <button type="button" className="button" disabled={busy} onClick={onClose}>
            {F.cancel}
          </button>
          <button type="submit" className="button primary" disabled={!ready || busy}>
            {busy ? F.checking : connection ? F.save : F.connect}
          </button>
        </footer>
      </form>
    </Modal>
  );
}
