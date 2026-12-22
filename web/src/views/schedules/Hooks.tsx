import type { Hook } from "@diablo/hub";
import { useState, type FormEvent } from "react";
import { copyText } from "../../lib/copy";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { PlanCard } from "./PlanCard";
import { sentence } from "./ScheduleForm";
import { whenWords } from "./when";
import { WORDS } from "./words";

const H = WORDS.hooks;

/** The web addresses a standing order can start on: what can call them, and each with its latest calls. */
export function Hooks({ hooks, writable, zone, onChanged }: { hooks: Hook[]; writable: boolean; zone: string; onChanged: () => Promise<void> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [name, setName] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!name?.trim() || busy) return;
    setBusy(true);
    try {
      await hub.addHook(name.trim());
      setName(null);
      await onChanged();
    } catch (error) {
      toast(errorText(error), "fail");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="hooks">
      <div className="hooks-head">
        <h2>{H.title}</h2>
        {name === null ? (
          <button type="button" className="button small" disabled={!writable} onClick={() => setName("")}>
            <Icon name="add" size={13} /> {H.new}
          </button>
        ) : null}
      </div>
      {name !== null ? (
        <form className="hooks-new" onSubmit={(e) => void add(e)}>
          <input className="input" autoFocus aria-label={H.name} placeholder={H.name} value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
          <button type="button" className="button" onClick={() => setName(null)}>
            {WORDS.form.cancel}
          </button>
          <button type="submit" className="button primary" disabled={!name.trim() || busy}>
            {WORDS.form.save}
          </button>
        </form>
      ) : null}
      <div className="hooks-reach">
        <b>{H.reach}</b>
        <span>
          <Icon name="done" size={14} /> {H.reach_yes}
        </span>
        <span className="no">
          <Icon name="close" size={14} /> {H.reach_no}
        </span>
      </div>
      {hooks.length ? (
        <div className="stack-list">
          {hooks.map((hook) => (
            <HookCard key={hook.id} hook={hook} writable={writable} zone={zone} onChanged={onChanged} />
          ))}
        </div>
      ) : null}
    </section>
  );
}

function HookCard({ hook, writable, zone, onChanged }: { hook: Hook; writable: boolean; zone: string; onChanged: () => Promise<void> }) {
  const { hub } = useHub();
  const newest = hook.calls[0];
  const copy = async () => {
    if (!(await copyText(await hub.hookAddress(hook.id)))) throw new Error(H.copy_failed);
    return H.copied;
  };
  const test = async () => {
    await hub.testHook(hook.id);
    return H.tested;
  };
  return (
    <PlanCard
      title={hook.name}
      icon="connections"
      kind={H.kind}
      when={
        <>
          <span>{newest ? fill(H.last, { when: whenWords(new Date(newest.at * 1000), zone).replace(/^(Today|Tomorrow|Yesterday)/, (day) => day.toLowerCase()) }) : H.no_calls}</span>
          {hook.signed ? <span className="mini-tag">{H.signed_on}</span> : null}
        </>
      }
      text=""
      set={[]}
      paused={false}
      writable={writable}
      zone={zone}
      acts={[{ icon: "copy", label: H.copy, run: copy }, { icon: "play", label: H.test, run: test }]}
      remove={async () => {
        await hub.deleteHook(hook.id);
        return WORDS.toasts.deleted;
      }}
      fresh={hook}
      onChanged={onChanged}
    >
      <Signature hook={hook} writable={writable} onChanged={onChanged} />
      {hook.calls.length ? (
        <>
          <h3 className="hooks-calls-head">{H.calls}</h3>
          <ul className="hooks-calls">
            {hook.calls.map((call, i) => (
              <li key={`${call.at}-${i}`}>
                <span className={`status-pill plan-state ${call.state === "taken" ? "good" : call.state === "unused" ? "muted" : "warn"}`}>{call.state === "taken" ? H.taken : H.not_taken}</span>
                <span className="hooks-call-when">{whenWords(new Date(call.at * 1000), zone)}</span>
                <span>{call.why ? sentence(call.why) : call.title}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </PlanCard>
  );
}

/** The key its calls are signed with. It goes to the hub and never comes back. */
function Signature({ hook, writable, onChanged }: { hook: Hook; writable: boolean; onChanged: () => Promise<void> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (value: string) => {
    setBusy(true);
    try {
      await hub.signHook(hook.id, value);
      setKey("");
      await onChanged();
    } catch (error) {
      toast(errorText(error), "fail");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="hooks-key"
      onSubmit={(e) => {
        e.preventDefault();
        if (key.trim()) void save(key.trim());
      }}
    >
      <label>
        <span>{H.signed}</span>
        <input className="input" type="password" autoComplete="off" value={key} maxLength={200} placeholder={hook.signed ? H.signed_on : H.signed_none} onChange={(e) => setKey(e.target.value)} />
      </label>
      {hook.signed && !key ? (
        <button type="button" className="button" disabled={!writable || busy} onClick={() => void save("")}>
          {H.signed_off}
        </button>
      ) : (
        <button type="submit" className="button" disabled={!writable || busy || !key.trim()}>
          {WORDS.form.save}
        </button>
      )}
    </form>
  );
}
