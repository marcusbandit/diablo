import type { Meetings as Found, OnlineMeeting } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { clock, day, sameDay } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { routeHash } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { LiveTalk } from "../talk/LiveTalk";
import { PastTalk } from "../talk/PastTalk";
import { Stepper } from "../talk/Stepper";
import { useLive } from "../talk/useLive";
import { WORDS as W } from "./words";

const LONGEST = { least: 1, most: 8 };

function Payoff() {
  return (
    <div className="web-show" aria-hidden>
      <div className="web-ask">{W.ask}</div>
      <div className="web-page call-card meet-card">
        <b>{W.card.title}</b>
        {W.card.parts.map(([title, lines]) => (
          <section key={title}>
            <h3>{title}</h3>
            <ul>
              {lines.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <div className="web-answer">{W.answer}</div>
    </div>
  );
}

function Setup({ found, busy, onSetUp }: { found: Found; busy: boolean; onSetUp: () => void }) {
  const at = found.step ? found.steps.indexOf(found.step) : -1;
  return (
    <div className="nod-card web-setup call-setup">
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
        {found.problem && !found.step ? (
          <div className="plan-trouble" role="alert">
            {found.problem}
          </div>
        ) : null}
        {found.lacks.length ? <div className="plan-trouble">{fill(W.lacks, { what: found.lacks.map((l) => l.label).join(", ") })}</div> : null}
        {found.step ? (
          <ol className="web-steps" role="status">
            {found.steps.map((step, i) => (
              <li key={step} data-at={i < at ? "done" : i === at ? "now" : "next"}>
                <i aria-hidden>{i < at ? <Icon name="done" size={12} /> : null}</i>
                {fill(W.steps[step], { box: found.box })}
              </li>
            ))}
          </ol>
        ) : (
          <div className="web-go">
            {found.browser ? (
              <button type="button" className="button primary" disabled={busy} onClick={onSetUp}>
                {fill(W.set_up, { box: found.box })}
              </button>
            ) : (
              <a className="button primary" href={routeHash({ view: "part", id: "browser" })}>
                {W.browser_first}
              </a>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

const when = (at: number, now: number): string => (sameDay(at, now) ? clock(at) : `${day(at)}, ${clock(at)}`);

function Coming({ rows, now, busy, onCallOff }: { rows: OnlineMeeting[]; now: number; busy: boolean; onCallOff: (id: string) => void }) {
  return (
    <section className="web-recent meet-coming">
      <h2>{W.coming}</h2>
      <ul>
        {rows.map((row) => (
          <li key={row.id}>
            <span className="web-title">{row.title}</span>
            <span className="web-site">{`${row.state === "coming" ? when(row.at, now) : W.joining}, ${row.service}`}</span>
            <button type="button" className="button small" aria-label={`${W.call_off}: ${row.title}`} disabled={busy} onClick={() => onCallOff(row.id)}>
              {W.call_off}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Online meetings: his seat in them beside his browser, the ones that come, one while it goes on, and the notes of the ones before. */
export function Meetings() {
  const { hub, link } = useHub();
  const toast = useToast();
  const live = useLive().filter((talk) => talk.kind === "meeting" && talk.began);
  const [found, setFound] = useState<Found | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);
  const working = useRef(false);

  const load = useCallback(
    async (work: () => Promise<Found>) => {
      const mine = ++asked.current;
      const next = await work();
      if (mine !== asked.current) return;
      if (working.current && !next.step && next.set_up && !next.problem) toast(W.ready);
      working.current = Boolean(next.step);
      setFound(next);
      setError("");
    },
    [toast],
  );
  const reload = useCallback(() => load(() => hub.meetings()).catch((e: unknown) => setError(errorText(e))), [hub, load]);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "meetings") void reload();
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
  const now = Date.now() / 1000;
  const coming = found?.coming.filter((row) => row.state !== "there") ?? [];
  const callOff = (id: string) => {
    const row = coming.find((each) => each.id === id);
    void run(row?.state === "joining" ? () => hub.leaveMeeting().then(() => hub.meetings()) : () => hub.callOffMeeting(id), W.called_off);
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
      {live.map((talk) => (
        <LiveTalk key={talk.id} talk={talk} />
      ))}
      {!found ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : !found.set_up || found.step ? (
        <Setup found={found} busy={busy} onSetUp={() => void run(() => hub.setUpMeetings())} />
      ) : (
        <>
          <article className={`nod-card plan-card pic-card ${found.on ? "" : "paused"}`}>
            <div className="plan-card-head web-head">
              <span className="plan-kind">
                <Icon name="meeting" size={16} />
              </span>
              <span className="plan-card-words">
                <b className="plan-card-title">{found.on ? fill(W.shown, { name: found.name }) : W.off}</b>
              </span>
              <button type="button" className={`toggle skill-switch ${found.on ? "on" : ""}`} role="switch" aria-checked={found.on} aria-label={W.switch} disabled={busy} onClick={() => void run(() => hub.changeMeetings({ on: !found.on }))}>
                <span className="knob" aria-hidden />
              </button>
            </div>
            <div className="pic-choices call-limits">
              <Stepper
                label={W.longest}
                value={fill(W.hours, { n: found.most_hours })}
                busy={busy}
                less={found.most_hours > LONGEST.least ? () => void run(() => hub.changeMeetings({ most_hours: found.most_hours - 1 })) : undefined}
                more={found.most_hours < LONGEST.most ? () => void run(() => hub.changeMeetings({ most_hours: found.most_hours + 1 })) : undefined}
              />
            </div>
            {found.problem ? (
              <div className="plan-trouble" role="alert">
                {found.problem}
              </div>
            ) : null}
            {found.lacks.length ? <div className="plan-trouble">{fill(W.lacks, { what: found.lacks.map((l) => l.label).join(", ") })}</div> : null}
            <div className="call-signed">
              <span>{found.box}</span>
              <button type="button" className="button small" disabled={busy || !found.browser} onClick={() => void run(() => hub.setUpMeetings())}>
                {W.again}
              </button>
            </div>
          </article>
          {coming.length ? <Coming rows={coming} now={now} busy={busy} onCallOff={callOff} /> : null}
          <section className="web-recent">
            <h2>{W.recent}</h2>
            {found.recent.length ? (
              <ul>
                {found.recent.map((row) => (
                  <PastTalk
                    key={row.id}
                    title={row.title}
                    pill={row.state === "failed" ? W.failed : ""}
                    side={row.service}
                    at={row.joined ?? row.at}
                    now={now}
                    dialogue={row.dialogue}
                    actions={
                      row.artifact ? (
                        <a className="button small" href={routeHash({ view: "artifact", id: row.artifact })}>
                          {W.notes}
                        </a>
                      ) : null
                    }
                  >
                    {row.result || row.problem}
                  </PastTalk>
                ))}
              </ul>
            ) : (
              <div className="empty-card">{W.none}</div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
