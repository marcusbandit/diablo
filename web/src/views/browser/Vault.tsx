import type { BrowserKeep, BrowserVault } from "@diablo/hub";
import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { until } from "./touch";
import { WORDS } from "./words";

const V = WORDS.vault;

function Line({ label, name, type = "text", required, mode }: { label: string; name: string; type?: string; required?: boolean; mode?: "numeric" | "url" }) {
  return (
    <label>
      <span>{label}</span>
      <input className="input" name={name} type={type} required={required} inputMode={mode} autoComplete="off" autoCapitalize="off" spellCheck={false} />
    </label>
  );
}

function Form({ title, onClose, onSend, children }: { title: string; onClose: () => void; onSend: (form: FormData) => Promise<string>; children: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const send = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setBusy(true);
    setError(await onSend(new FormData(e.currentTarget)));
    setBusy(false);
  };
  return (
    <Modal label={title} onClose={onClose}>
      <form className="web-form" onSubmit={(e) => void send(e)}>
        <h2>{title}</h2>
        {children}
        {error ? (
          <div className="plan-trouble" role="alert">
            {error}
          </div>
        ) : null}
        <div className="buttons">
          <button type="submit" className="button primary" disabled={busy}>
            {V.save}
          </button>
          <button type="button" className="button" onClick={onClose}>
            {WORDS.cancel}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** The logins and cards his browser types for him. They go in here and never come back out. */
export function Vault() {
  const { hub } = useHub();
  const toast = useToast();
  const [saved, setSaved] = useState<BrowserVault | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<"" | "login" | "card">("");
  const [busy, setBusy] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const load = useCallback(() => {
    hub.browserVault().then(
      (found) => {
        setSaved(found);
        setError("");
      },
      (e: unknown) => setError(errorText(e)),
    );
  }, [hub]);
  useEffect(load, [load]);

  const keep = async (what: BrowserKeep): Promise<string> => {
    try {
      const found = await hub.keepInBrowser(what);
      setSaved(found);
      setOpen("");
      toast(found.found === undefined ? V.saved : V.taken.replace("{kept}", String(found.kept)).replace("{found}", String(found.found)));
      return "";
    } catch (e) {
      return errorText(e);
    }
  };
  const drop = async (id: string) => {
    setBusy(true);
    try {
      setSaved(await hub.dropFromBrowser(id));
      if (id !== "unread") toast(V.removed);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };
  const take = async (chosen: File | undefined) => {
    if (!chosen) return;
    setBusy(true);
    const wrong = await keep({ csv: await chosen.text() });
    if (wrong) toast(wrong, "fail");
    setBusy(false);
  };
  const text = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
  const rows = saved ? [...saved.cards.map((card) => ({ id: card.id, title: card.name, about: card.until, tag: V.card, warn: false })), ...saved.logins.map((login) => ({ id: login.id, title: login.site, about: login.name, tag: login.refused ? V.refused : login.code ? V.with_code : "", warn: login.refused }))] : [];

  return (
    <section className="web-recent">
      <div className="web-heading">
        <h2>{V.title}</h2>
        <span className="web-actions">
          <button type="button" className="button small" disabled={busy || !saved || saved.broken} onClick={() => setOpen("login")}>
            {V.add_login}
          </button>
          <button type="button" className="button small" disabled={busy || !saved || saved.broken} onClick={() => file.current?.click()}>
            {V.import}
          </button>
          <button type="button" className="button small" disabled={busy || !saved || saved.broken} onClick={() => setOpen("card")}>
            {V.add_card}
          </button>
        </span>
        <input
          ref={file}
          type="file"
          accept=".csv,text/csv"
          hidden
          aria-label={V.import}
          onChange={(e) => {
            void take(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : saved?.broken ? (
        <div className="plan-trouble" role="alert">
          {saved.lost ? V.lost : V.broken}
          <button type="button" className="button small" disabled={busy} onClick={() => void drop("unread")}>
            {V.start_over}
          </button>
        </div>
      ) : rows.length ? (
        <ul>
          {rows.map((row) => (
            <li key={row.id} className="web-login">
              <span className="web-title">
                {row.title} <span className="web-site">{row.about}</span> {row.tag ? <span className={row.warn ? "status-pill warn" : "mini-tag"}>{row.tag}</span> : null}
              </span>
              <span />
              <button type="button" className="icon-btn" disabled={busy} onClick={() => void drop(row.id)} title={V.remove} aria-label={`${V.remove} ${row.title}`}>
                <Icon name="trash" size={15} />
              </button>
            </li>
          ))}
        </ul>
      ) : saved ? (
        <div className="empty-card">{V.none}</div>
      ) : null}
      {open === "login" ? (
        <Form title={V.add_login} onClose={() => setOpen("")} onSend={(form) => keep({ login: { site: text(form, "site"), name: text(form, "who"), password: String(form.get("word") ?? ""), seed: text(form, "seed") } })}>
          <Line label={V.site} name="site" mode="url" required />
          <Line label={V.name} name="who" />
          <Line label={V.password} name="word" type="password" required />
          <Line label={V.seed} name="seed" type="password" />
        </Form>
      ) : null}
      {open === "card" ? (
        <Form
          title={V.add_card}
          onClose={() => setOpen("")}
          onSend={(form) => {
            const date = until(text(form, "until"));
            return date ? keep({ card: { number: text(form, "number"), ...date, holder: text(form, "holder") } }) : Promise.resolve(V.bad_date);
          }}
        >
          <Line label={V.number} name="number" mode="numeric" required />
          <Line label={V.until} name="until" mode="numeric" required />
          <Line label={V.holder} name="holder" />
        </Form>
      ) : null}
    </section>
  );
}
