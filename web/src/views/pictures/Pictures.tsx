import type { PictureJob, PictureModel, Pictures as Found, PicturesChange } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ago } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { openArtifact } from "../../lib/openArtifact";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Fox } from "./Fox";
import { money } from "./money";
import { WORDS as W } from "./words";

const STEP = 0.5;
const MOST = 50;

function Payoff() {
  return (
    <div className="web-show" aria-hidden>
      <div className="web-ask">{W.ask}</div>
      <Fox />
      <div className="web-ask">{W.change}</div>
      <Fox small />
    </div>
  );
}

function Pick({ label, models, value, price, busy, onPick }: { label: string; models: PictureModel[]; value: string; price: (m: PictureModel) => string; busy: boolean; onPick: (id: string) => void }) {
  const ready = models.filter((m) => m.ready);
  const shown = ready.length ? ready : models;
  const twice = new Set(shown.map((m) => m.provider)).size > 1;
  return (
    <label className="pic-pick">
      <span>{label}</span>
      <span className="plan-select">
        <select className="input" value={value || shown[0]?.id} disabled={busy || !ready.length} onChange={(e) => onPick(e.target.value)}>
          {shown.map((m) => (
            <option key={m.id} value={m.id}>
              {`${m.name}${twice ? ` (${m.provider})` : ""}, ${price(m)}`}
            </option>
          ))}
        </select>
        <Icon name="chevron" size={13} />
      </span>
    </label>
  );
}

function Choices({ found, busy, change }: { found: Found; busy: boolean; change: (c: PicturesChange) => void }) {
  const move = (by: number) => change({ day_cap: Math.min(MOST, Math.max(0, found.day_cap + by)) });
  return (
    <div className="pic-choices">
      <Pick label={W.picture_model} models={found.models} value={found.model} busy={busy} price={(m) => fill(W.a_picture, { price: money(m.price) })} onPick={(model) => change({ model })} />
      {found.video_models.some((m) => m.ready) || !found.ready ? (
        <Pick
          label={W.video_model}
          models={found.video_models}
          value={found.video_model}
          busy={busy}
          price={(m) => fill(W.a_video, { price: money(m.price * found.seconds), n: found.seconds })}
          onPick={(video_model) => change({ video_model })}
        />
      ) : null}
      <div className="pic-pick">
        <span>{W.limit}</span>
        <span className="pic-limit">
          <button type="button" className="button small" aria-label={W.less} disabled={busy || found.day_cap <= 0} onClick={() => move(-STEP)}>
            <Icon name="minus" size={15} />
          </button>
          <output>{money(found.day_cap)}</output>
          <button type="button" className="button small" aria-label={W.more} disabled={busy || found.day_cap >= MOST} onClick={() => move(STEP)}>
            <Icon name="plus" size={15} />
          </button>
        </span>
      </div>
    </div>
  );
}

function Key({ found, busy, onSave }: { found: Found; busy: boolean; onSave: (key: string) => void }) {
  const [key, setKey] = useState("");
  const row = found.keys[0];
  const send = (e: FormEvent) => {
    e.preventDefault();
    if (key.trim()) onSave(key.trim());
  };
  if (!row) return null;
  return (
    <form className="pic-key" onSubmit={send}>
      <b>{W.key_step}</b>
      <a className="button" href={row.page} target="_blank" rel="noopener noreferrer">
        {W.key_open}
        <Icon name="open" size={14} />
      </a>
      <input className="input" type="password" autoComplete="off" value={key} aria-label={W.key_field} placeholder={W.key_field} onChange={(e) => setKey(e.target.value)} />
      <button type="submit" className="button primary" disabled={busy || !key.trim()}>
        {W.key_save}
      </button>
    </form>
  );
}

const cost = (job: PictureJob): string => (job.cost !== null ? money(job.cost) : fill(W.about, { price: money(job.expected) }));

function Recent({ jobs, now }: { jobs: PictureJob[]; now: number }) {
  return (
    <section className="web-recent">
      <h2>{W.recent}</h2>
      {jobs.length ? (
        <ul>
          {jobs.map((job) => (
            <li key={job.id} className="pic-job">
              <Icon name={job.kind === "video" ? "video" : "picture"} size={17} />
              {job.artifact ? (
                <button type="button" className="pic-open" onClick={() => openArtifact(job.artifact, job.version || null)}>
                  {job.title}
                </button>
              ) : (
                <span className="web-title">
                  {job.title}
                  <span className={`status-pill plan-state ${job.state === "running" ? "" : "muted"}`} title={job.problem || undefined}>
                    {job.state === "running" ? W.running : W.failed}
                  </span>
                </span>
              )}
              <span className="web-site">{cost(job)}</span>
              <time dateTime={new Date(job.created * 1000).toISOString()}>{ago(job.created, now)}</time>
            </li>
          ))}
        </ul>
      ) : (
        <div className="empty-card">{W.none}</div>
      )}
    </section>
  );
}

/** Pictures and videos: turning them on with the price in sight, the models, the daily limit, and what was made. */
export function Pictures() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [found, setFound] = useState<Found | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);

  const load = useCallback(async (work: () => Promise<Found>) => {
    const mine = ++asked.current;
    const next = await work();
    if (mine !== asked.current) return;
    setFound(next);
    setError("");
  }, []);
  const reload = useCallback(() => load(() => hub.pictures()).catch((e: unknown) => setError(errorText(e))), [hub, load]);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "pictures") void reload();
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
  const change = (c: PicturesChange, done?: string) => void run(() => hub.changePictures(c), done);
  const saveKey = (key: string) =>
    void run(async () => {
      await hub.saveKey(found?.keys[0]?.id ?? "openrouter", { key });
      return hub.pictures();
    });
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
      {!found ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : fresh || !found.ready ? (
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
            <Choices found={found} busy={busy} change={change} />
            {found.ready ? (
              <div className="web-go">
                <button type="button" className="button primary" disabled={busy} onClick={() => change({ on: true }, W.turned_on)}>
                  {W.turn_on}
                </button>
              </div>
            ) : (
              <Key found={found} busy={busy} onSave={saveKey} />
            )}
          </div>
        </div>
      ) : (
        <>
          <article className={`nod-card plan-card pic-card ${found.on ? "" : "paused"}`}>
            <div className="plan-card-head web-head">
              <span className="plan-kind">
                <Icon name="picture" size={16} />
              </span>
              <span className="plan-card-words">
                <b className="plan-card-title">{found.on ? fill(W.today, { spent: money(found.spent), limit: money(found.day_cap) }) : W.off}</b>
              </span>
              <button type="button" className={`toggle skill-switch ${found.on ? "on" : ""}`} role="switch" aria-checked={found.on} aria-label={W.switch} disabled={busy} onClick={() => change({ on: !found.on })}>
                <span className="knob" aria-hidden />
              </button>
            </div>
            <Choices found={found} busy={busy} change={change} />
          </article>
          <Recent jobs={found.recent} now={Date.now() / 1000} />
        </>
      )}
    </div>
  );
}
