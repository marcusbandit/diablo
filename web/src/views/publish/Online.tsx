import type { Online as Found, OnlinePage } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { KIND_ICONS } from "../../blocks/artifact";
import { ago } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { ONLINE_WORDS as W } from "../../lib/onlineWords";
import { openArtifact } from "../../lib/openArtifact";
import { routeHash } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { Address, PutOnline } from "./PutOnline";

function Payoff() {
  return (
    <div className="web-show" aria-hidden>
      <div className="web-ask">{W.ask}</div>
      <div className="web-page">
        <div className="web-bar">
          <Icon name="lock" size={12} />
          <span>{W.address}</span>
        </div>
        <div className="web-body out-timer">
          <b>{W.page}</b>
          <span>{W.time}</span>
          <i>{W.start}</i>
        </div>
      </div>
      <div className="web-answer">{W.answer}</div>
    </div>
  );
}

function Setup({ found, busy, onConnect }: { found: Found; busy: boolean; onConnect: (token: string) => void }) {
  const [token, setToken] = useState("");
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (token.trim()) onConnect(token.trim());
  };
  return (
    <div className="nod-card web-setup">
      <Payoff />
      <div className="web-start">
        <h2>{W.gets}</h2>
        <ul className="payoff">
          {W.facts.map((fact) => (
            <li key={fact}>
              <Icon name="done" size={16} /> {fact}
            </li>
          ))}
        </ul>
        <ol className="out-steps">
          {W.steps.map((step, i) => (
            <li key={step}>
              <span>{step}</span>
              {i === 0 ? (
                <a className="button" href={found.host.token_page} target="_blank" rel="noopener noreferrer">
                  {W.open_host}
                  <Icon name="open" size={14} />
                </a>
              ) : i === W.steps.length - 1 ? (
                <form className="out-token" onSubmit={send}>
                  <input className="input" type="password" autoComplete="off" value={token} aria-label={W.token} placeholder={W.token} onChange={(e) => setToken(e.target.value)} />
                  <button type="submit" className="button primary" disabled={busy || !token.trim()}>
                    {busy ? W.connecting : W.connect}
                  </button>
                </form>
              ) : null}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

function Row({ page, now, busy, onUpdate, onDown }: { page: OnlinePage; now: number; busy: boolean; onUpdate: () => void; onDown: () => void }) {
  const behind = page.newest !== page.version;
  const state = page.state === "unsure" ? W.unsure : page.deleted ? W.deleted : "";
  return (
    <li className="nod-card out-row">
      <span className="plan-kind">
        <Icon name={KIND_ICONS[page.kind] ?? "page"} size={16} />
      </span>
      <div className="out-words">
        <span className="out-title">
          <button type="button" className="pic-open" onClick={() => openArtifact(page.artifact)}>
            {page.title}
          </button>
          {state ? <span className="status-pill plan-state">{state}</span> : null}
        </span>
        <Address url={page.address} />
        <span className="out-facts">{`${behind ? fill(W.behind, { version: page.version, newest: page.newest }) : fill(W.current, { version: page.version })}, ${ago(page.changed, now)}`}</span>
      </div>
      <div className="out-actions">
        {(behind || page.state === "unsure") && !page.deleted ? (
          <button type="button" className="button small primary" disabled={busy} onClick={onUpdate}>
            {page.state === "unsure" ? W.retry : W.update}
          </button>
        ) : null}
        <button type="button" className="button small" disabled={busy} onClick={onDown}>
          {W.down}
        </button>
      </div>
    </li>
  );
}

/** What he put online, with updating it and taking it down, and before that connecting the host it goes to. */
export function Online() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [found, setFound] = useState<Found | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [updating, setUpdating] = useState("");
  const [leaving, setLeaving] = useState(false);
  const asked = useRef(0);

  const load = useCallback(async (work: () => Promise<Found>) => {
    const mine = ++asked.current;
    const next = await work();
    if (mine !== asked.current) return;
    setFound(next);
    setError("");
  }, []);
  const reload = useCallback(() => load(() => hub.online()).catch((e: unknown) => setError(errorText(e))), [hub, load]);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "publish" || e.kind === "artifact") void reload();
  });
  const run = async (work: () => Promise<Found>, done?: string) => {
    setBusy(true);
    try {
      await load(work);
      if (done) toast(done);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };
  const leave = () => {
    setLeaving(false);
    void run(() => hub.disconnectHost(true));
  };

  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{W.title}</h1>
      </div>
      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : null}
      {!found ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : (
        <>
          {found.on ? (
            <article className="nod-card out-host">
              <span className="plan-kind">
                <Icon name="web" size={16} />
              </span>
              <span className="out-words">
                <b className="plan-card-title">{fill(W.connected, { host: found.host.name })}</b>
                <span className="out-facts">{found.home}</span>
              </span>
              <button type="button" className="button small" disabled={busy} onClick={() => (found.pages.length ? setLeaving(true) : void run(() => hub.disconnectHost(false)))}>
                {W.disconnect}
              </button>
            </article>
          ) : (
            <Setup found={found} busy={busy} onConnect={(token) => void run(() => hub.connectHost(token))} />
          )}
          {found.pages.length ? (
            <ul className="out-list">
              {found.pages.map((page) => (
                <Row
                  key={page.artifact}
                  page={page}
                  now={Date.now() / 1000}
                  busy={busy || !found.on}
                  onUpdate={() => setUpdating(page.artifact)}
                  onDown={() => void run(() => hub.takeDown(page.artifact), W.is_down)}
                />
              ))}
            </ul>
          ) : found.on ? (
            <div className="empty-card out-none">
              {W.none}
              <a className="button small" href={routeHash({ view: "part", id: "artifacts" })}>
                {W.choose}
              </a>
            </div>
          ) : null}
        </>
      )}
      {updating ? <PutOnline artifact={updating} onClose={() => setUpdating("")} /> : null}
      {leaving ? (
        <Modal label={W.disconnect} className="out-modal" onClose={() => setLeaving(false)}>
          <header className="out-head">
            <h2>{W.leave_ask}</h2>
          </header>
          <div className="out-go">
            <button type="button" className="button primary" onClick={leave}>
              {W.leave}
            </button>
            <button type="button" className="button" onClick={() => setLeaving(false)}>
              {W.keep}
            </button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
