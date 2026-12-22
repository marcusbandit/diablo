import type { OwnBrowser } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { ago } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { WORDS as W } from "./words";

const on = (text: string, box: string) => text.replace("{box}", () => box);

function Payoff() {
  return (
    <div className="web-show" aria-hidden>
      <div className="web-ask">{W.ask}</div>
      <div className="web-page">
        <div className="web-bar">
          <Icon name="lock" size={12} />
          <span>{W.address}</span>
        </div>
        <div className="web-body">
          <b>{W.page}</b>
          {W.rows.map(([day, open], i) => (
            <div key={day} className={i === W.row ? "web-row read" : "web-row"}>
              <span>{day}</span>
              <span>{open}</span>
            </div>
          ))}
        </div>
      </div>
      <div className="web-answer">{W.answer}</div>
    </div>
  );
}

function Setup({ own, busy, onSetUp, onLeave }: { own: OwnBrowser; busy: boolean; onSetUp: (box: string) => void; onLeave?: () => void }) {
  const [box, setBox] = useState(own.box);
  const working = own.state === "working";
  const at = own.step ? own.steps.indexOf(own.step) : -1;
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
        {own.problem && !working ? (
          <div className="plan-trouble" role="alert">
            {own.problem}
          </div>
        ) : null}
        {working ? (
          <ol className="web-steps" role="status">
            {own.steps.map((step, i) => (
              <li key={step} data-at={i < at ? "done" : i === at ? "now" : "next"}>
                <i aria-hidden>{i < at ? <Icon name="done" size={12} /> : null}</i>
                {on(W.steps[step], own.box)}
              </li>
            ))}
          </ol>
        ) : (
          <div className="web-go">
            {own.boxes.length > 1 ? (
              <label className="web-box">
                <span>{W.box}</span>
                <span className="plan-select">
                  <select className="input" value={box} onChange={(e) => setBox(e.target.value)}>
                    {own.boxes.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </select>
                  <Icon name="chevron" size={13} />
                </span>
              </label>
            ) : null}
            <button type="button" className="button primary" disabled={busy} onClick={() => onSetUp(box)}>
              {W.set_up}
            </button>
            {onLeave ? (
              <button type="button" className="button" onClick={onLeave}>
                {W.cancel}
              </button>
            ) : null}
          </div>
        )}
      </div>
    </div>
  );
}

function Lines({ title, rows }: { title: string; rows: { id: number | string; at: number; site: string; title: string }[] }) {
  const now = Date.now() / 1000;
  return (
    <section className="web-recent">
      <h2>{title}</h2>
      {rows.length ? (
        <ul>
          {rows.map((row) => (
            <li key={row.id}>
              <span className="web-title">{row.title || row.site}</span>
              <span className="web-site">{row.site}</span>
              <time dateTime={new Date(row.at * 1000).toISOString()}>{ago(row.at, now)}</time>
            </li>
          ))}
        </ul>
      ) : (
        <div className="empty-card">{W.none}</div>
      )}
    </section>
  );
}

/** The browser he drives himself: setting it up, switching it off, and what he opened. */
export function Browser() {
  const { hub, link } = useHub();
  const [own, setOwn] = useState<OwnBrowser | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [again, setAgain] = useState(false);
  const toast = useToast();
  const asked = useRef(0);
  const began = useRef(false);

  const load = useCallback(
    async (work: () => Promise<OwnBrowser>) => {
      const mine = ++asked.current;
      const found = await work();
      if (mine !== asked.current) return;
      setOwn(found);
      setError("");
      if (found.state === "working") began.current = true;
      else if (began.current) {
        began.current = false;
        if (found.state === "ready" && !found.problem) {
          setAgain(false);
          toast(W.ready);
        }
      }
    },
    [toast],
  );
  const reload = useCallback(() => load(() => hub.browser()).catch((e: unknown) => setError(errorText(e))), [hub, load]);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "browser" || (e.kind === "turn" && e.state === "done")) void reload();
  });

  const change = async (work: () => Promise<OwnBrowser>, done?: string) => {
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
  const setting = own && (own.state !== "ready" || again);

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
      {!own ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : setting ? (
        <Setup key={own.box} own={own} busy={busy} onSetUp={(box) => void change(() => hub.setUpBrowser(box))} onLeave={again ? () => setAgain(false) : undefined} />
      ) : (
        <>
          <article className={`nod-card plan-card ${own.on ? "" : "paused"}`}>
            <div className="plan-card-head web-head">
              <span className="plan-kind">
                <Icon name="browser" size={16} />
              </span>
              <span className="plan-card-words">
                <b className="plan-card-title">{on(W.runs_on, own.box)}</b>
                {own.on ? null : (
                  <span className="plan-card-when">
                    <span className="status-pill plan-state muted">{W.off}</span>
                  </span>
                )}
              </span>
              <span className="web-actions">
                {own.on ? (
                  <button type="button" className="button small" disabled={busy} onClick={() => void change(() => hub.stopBrowser(), W.stopped)}>
                    {W.stop}
                  </button>
                ) : null}
                <button type="button" className="button small" disabled={busy} onClick={() => setAgain(true)}>
                  {W.again}
                </button>
              </span>
              <button
                type="button"
                className={`toggle skill-switch ${own.on ? "on" : ""}`}
                role="switch"
                aria-checked={own.on}
                aria-label={W.switch}
                disabled={busy}
                onClick={() => void change(() => hub.useBrowser(!own.on))}
              >
                <span className="knob" aria-hidden />
              </button>
            </div>
            {own.problem ? (
              <p className="plan-run-error web-problem" role="status">
                {own.problem}
              </p>
            ) : null}
          </article>
          {own.done.length ? <Lines title={W.did} rows={own.done.map(({ what, ...deed }) => ({ ...deed, title: what }))} /> : null}
          <Lines title={W.recent} rows={own.pages} />
        </>
      )}
    </div>
  );
}
