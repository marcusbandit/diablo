import type { Calls as Found, CallsChange, PhoneCall, PhoneProvider, Talk } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ago } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Lines } from "../talk/Lines";
import { LiveTalk } from "../talk/LiveTalk";
import { useLive } from "../talk/useLive";
import { WORDS as T } from "../talk/words";
import { WORDS as W } from "./words";

const LIMIT = { step: 1, most: 100 };
const LONGEST = { step: 5, least: 5, most: 30 };

export const euros = (value: number): string => `€${value.toFixed(value < 0.1 ? 3 : 2).replace(/(\.\d\d)0$/, "$1")}`;

function Payoff() {
  return (
    <div className="web-show" aria-hidden>
      <div className="web-ask">{W.ask}</div>
      <div className="web-page call-card">
        <b>{W.card.question}</b>
        {W.card.rows.map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            <span>{value}</span>
          </div>
        ))}
      </div>
      <div className="web-answer">{W.answer}</div>
    </div>
  );
}

function Stepper({ label, value, busy, less, more }: { label: string; value: string; busy: boolean; less?: () => void; more?: () => void }) {
  return (
    <div className="pic-pick">
      <span>{label}</span>
      <span className="pic-limit">
        <button type="button" className="button small" aria-label={`${W.less}: ${label}`} disabled={busy || !less} onClick={less}>
          <Icon name="minus" size={15} />
        </button>
        <output>{value}</output>
        <button type="button" className="button small" aria-label={`${W.more}: ${label}`} disabled={busy || !more} onClick={more}>
          <Icon name="add" size={15} />
        </button>
      </span>
    </div>
  );
}

function Limits({ found, busy, change }: { found: Found; busy: boolean; change: (c: CallsChange) => void }) {
  const cap = found.month_cap;
  const most = found.most_minutes;
  return (
    <div className="pic-choices call-limits">
      <Stepper
        label={W.limit}
        value={euros(cap)}
        busy={busy}
        less={cap > 0 ? () => change({ month_cap: Math.max(0, cap - LIMIT.step) }) : undefined}
        more={cap < LIMIT.most ? () => change({ month_cap: Math.min(LIMIT.most, cap + LIMIT.step) }) : undefined}
      />
      <Stepper
        label={W.longest}
        value={fill(W.minutes, { n: most })}
        busy={busy}
        less={most > LONGEST.least ? () => change({ most_minutes: Math.max(LONGEST.least, most - LONGEST.step) }) : undefined}
        more={most < LONGEST.most ? () => change({ most_minutes: Math.min(LONGEST.most, most + LONGEST.step) }) : undefined}
      />
    </div>
  );
}

const price = (p: PhoneProvider): string =>
  p.own ? p.name : [`${p.name}, ${fill(W.prices.month, { price: euros(p.month) })}`, fill(W.prices.minute, { price: euros(p.minute) }), ...(p.locked ? [] : [W.plain])].join(", ");

type Fields = { host: string; user: string; password: string; caller: string; price: string };

/** Getting a phone account, step by step, and proving that it works. */
function Account({ found, busy, onSave, onCancel }: { found: Found; busy: boolean; onSave: (provider: PhoneProvider, fields: Fields) => void; onCancel?: () => void }) {
  const [id, setId] = useState(found.provider || found.providers[0]?.id || "");
  const [fields, setFields] = useState<Fields>({ host: found.host, user: found.user, password: "", caller: found.caller, price: found.price ? String(found.price) : "" });
  const provider = found.providers.find((p) => p.id === id);
  if (!provider) return null;
  const wanted: (keyof Fields)[] = provider.own ? ["host", "user", "password", "caller", "price"] : ["user", "password", "caller"];
  const cost = Number(fields.price.replace(",", "."));
  const whole = wanted.every((name) => fields[name].trim()) && (!provider.own || cost > 0);
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (whole) onSave(provider, fields);
  };
  return (
    <form className="call-account" onSubmit={send}>
      <label className="pic-pick">
        <span>{W.company}</span>
        <span className="plan-select">
          <select className="input" value={id} disabled={busy} onChange={(e) => setId(e.target.value)}>
            {found.providers.map((p) => (
              <option key={p.id} value={p.id}>
                {price(p)}
              </option>
            ))}
          </select>
          <Icon name="chevron" size={13} />
        </span>
      </label>
      <ol className="call-steps">
        {(W.steps[id] ?? []).map(([text, link, open]) => (
          <li key={text}>
            <span>{text}</span>
            {link ? (
              <a className="button small" href={link} target="_blank" rel="noopener noreferrer">
                {open}
                <Icon name="open" size={13} />
              </a>
            ) : null}
          </li>
        ))}
      </ol>
      <div className="call-fields">
        {wanted.map((name) => (
          <label key={name} className="pic-pick">
            <span>{W.fields[name]}</span>
            <input
              className="input"
              type={name === "password" ? "password" : "text"}
              inputMode={name === "caller" ? "tel" : name === "price" ? "decimal" : undefined}
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
              value={fields[name]}
              onChange={(e) => setFields({ ...fields, [name]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <div className="web-go">
        <button type="submit" className="button primary" disabled={busy || !whole}>
          {busy ? W.signing_in : W.sign_in}
        </button>
        {onCancel ? (
          <button type="button" className="button" onClick={onCancel}>
            {W.cancel}
          </button>
        ) : null}
      </div>
    </form>
  );
}

function Abroad({ found, busy, change }: { found: Found; busy: boolean; change: (c: CallsChange) => void }) {
  const [number, setNumber] = useState("");
  const [each, setEach] = useState("");
  const cost = Number(each.replace(",", "."));
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!number.trim() || !(cost > 0)) return;
    change({ abroad: [...found.abroad, { number: number.trim(), price: cost }] });
    setNumber("");
    setEach("");
  };
  return (
    <section className="web-recent call-abroad">
      <h2>{W.abroad}</h2>
      <ul>
        {found.abroad.map((row) => (
          <li key={row.number}>
            <span className="web-title">{row.number}</span>
            <span className="web-site">{fill(W.prices.minute, { price: euros(row.price) })}</span>
            <button type="button" className="button small" aria-label={fill(W.remove, { number: row.number })} disabled={busy} onClick={() => change({ abroad: found.abroad.filter((a) => a.number !== row.number) })}>
              <Icon name="trash" size={14} />
            </button>
          </li>
        ))}
        <li>
          <form onSubmit={add}>
            <input className="input" inputMode="tel" value={number} aria-label={W.abroad_number} placeholder={W.abroad_number} onChange={(e) => setNumber(e.target.value)} />
            <input className="input" inputMode="decimal" value={each} aria-label={W.abroad_price} placeholder={W.abroad_price} onChange={(e) => setEach(e.target.value)} />
            <button type="submit" className="button" disabled={busy || !number.trim() || !(cost > 0)}>
              {W.add}
            </button>
          </form>
        </li>
      </ul>
    </section>
  );
}

const OPEN = ["waiting", "calling", "talking"];

/** A call before there are words to show: it waits its turn, or he gets ready for it. */
function Coming({ call }: { call: PhoneCall }) {
  const { hub } = useHub();
  const toast = useToast();
  return (
    <article className="nod-card talk-live">
      <header>
        <span className="pulse" aria-hidden />
        <b>{fill(T.rings, { name: call.who })}</b>
        <button type="button" className="button danger" onClick={() => void hub.hangUpPhone().catch((e: unknown) => toast(errorText(e), "fail"))}>
          {T.hang_up.call}
        </button>
      </header>
    </article>
  );
}

const paid = (call: PhoneCall): string => (call.cost !== null ? `€${call.cost.toFixed(2)}` : fill(W.about, { price: euros(call.expected) }));

/** One call of the past. A tap opens what was said. */
function Past({ call, now }: { call: PhoneCall; now: number }) {
  const { hub } = useHub();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [talk, setTalk] = useState<Talk | null>(null);
  const show = () => {
    setOpen(!open);
    if (!open && call.dialogue) hub.talk(call.dialogue).then(setTalk, (e: unknown) => toast(errorText(e), "fail"));
  };
  const forget = async () => {
    try {
      await hub.forgetTalk(call.dialogue);
      setTalk(await hub.talk(call.dialogue));
      toast(T.forgotten);
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };
  const running = OPEN.includes(call.state);
  return (
    <li className="call-row">
      <button type="button" className="call-open" aria-expanded={open} onClick={show}>
        <span className="web-title">
          {call.who}
          {running || call.state === "failed" ? <span className={`status-pill plan-state ${running ? "" : "muted"}`}>{running ? W.running : W.failed}</span> : null}
        </span>
        <span className="web-site">{paid(call)}</span>
        <time dateTime={new Date(call.created * 1000).toISOString()}>{ago(call.created, now)}</time>
        <Icon name="chevron" size={13} />
      </button>
      {open ? (
        <div className="call-said">
          <p>{call.result || call.problem || call.why}</p>
          {talk?.lines.length ? (
            <>
              <Lines talk={talk} />
              {talk.live ? null : (
                <button type="button" className="button small" onClick={() => void forget()}>
                  {T.forget}
                </button>
              )}
            </>
          ) : talk ? (
            <span className="web-site">{T.no_words}</span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

/** Phone calls: getting a phone account with the price in sight, the limits, a call while it goes on, and the ones before. */
export function Calls() {
  const { hub, link } = useHub();
  const toast = useToast();
  const live = useLive().filter((talk) => talk.kind === "call");
  const [found, setFound] = useState<Found | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [changing, setChanging] = useState(false);
  const asked = useRef(0);

  const load = useCallback(async (work: () => Promise<Found>) => {
    const mine = ++asked.current;
    const next = await work();
    if (mine !== asked.current) return;
    setFound(next);
    setError("");
  }, []);
  const reload = useCallback(() => load(() => hub.calls()).catch((e: unknown) => setError(errorText(e))), [hub, load]);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "calls") void reload();
  });

  const run = async (work: () => Promise<Found>, done?: string) => {
    setBusy(true);
    try {
      await load(work);
      setChanging(false);
      if (done) toast(done);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };
  const change = (c: CallsChange, done?: string) => void run(() => hub.changeCalls(c), done);
  const save = (provider: PhoneProvider, fields: Fields) =>
    void run(
      () => hub.signInToPhone({ provider: provider.id, user: fields.user, password: fields.password, caller: fields.caller, ...(provider.own ? { host: fields.host, price: Number(fields.price.replace(",", ".")) } : {}) }),
      W.signed_in,
    );
  const coming = found ? found.recent.filter((call) => (call.state === "waiting" || call.state === "calling") && !live.some((talk) => talk.id === call.dialogue)) : [];
  const fresh = found && !found.on && !found.recent.length;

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
      {coming.map((call) => (
        <Coming key={call.id} call={call} />
      ))}
      {!found ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : !found.account || fresh ? (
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
            {found.account && !changing ? (
              <>
                <Limits found={found} busy={busy} change={change} />
                {found.lacks.length ? <div className="plan-trouble">{fill(W.lacks, { what: found.lacks.map((l) => l.label).join(", ") })}</div> : null}
                <div className="web-go">
                  <button type="button" className="button primary" disabled={busy || found.lacks.length > 0} onClick={() => change({ on: true }, W.turned_on)}>
                    {W.turn_on}
                  </button>
                  <button type="button" className="button" disabled={busy} onClick={() => setChanging(true)}>
                    {W.change}
                  </button>
                </div>
              </>
            ) : (
              <Account found={found} busy={busy} onSave={save} onCancel={found.account ? () => setChanging(false) : undefined} />
            )}
          </div>
        </div>
      ) : (
        <>
          <article className={`nod-card plan-card pic-card ${found.on ? "" : "paused"}`}>
            <div className="plan-card-head web-head">
              <span className="plan-kind">
                <Icon name="call" size={16} />
              </span>
              <span className="plan-card-words">
                <b className="plan-card-title">{found.on ? fill(W.month, { spent: euros(found.spent), limit: euros(found.month_cap) }) : W.off}</b>
              </span>
              <button type="button" className={`toggle skill-switch ${found.on ? "on" : ""}`} role="switch" aria-checked={found.on} aria-label={W.switch} disabled={busy} onClick={() => change({ on: !found.on })}>
                <span className="knob" aria-hidden />
              </button>
            </div>
            <Limits found={found} busy={busy} change={change} />
            {changing ? (
              <Account found={found} busy={busy} onSave={save} onCancel={() => setChanging(false)} />
            ) : (
              <div className="call-signed">
                <span>{fill(W.same, { user: `${found.user}, ${found.providers.find((p) => p.id === found.provider)?.name ?? ""}` })}</span>
                <button type="button" className="button small" disabled={busy} onClick={() => setChanging(true)}>
                  {W.change}
                </button>
                <button type="button" className="button small" disabled={busy} onClick={() => void run(() => hub.signOutOfPhone())}>
                  {W.sign_out}
                </button>
              </div>
            )}
          </article>
          <section className="web-recent">
            <h2>{W.recent}</h2>
            {found.recent.length ? (
              <ul>
                {found.recent.map((call) => (
                  <Past key={call.id} call={call} now={Date.now() / 1000} />
                ))}
              </ul>
            ) : (
              <div className="empty-card">{W.none}</div>
            )}
          </section>
          <Abroad found={found} busy={busy} change={change} />
        </>
      )}
    </div>
  );
}
