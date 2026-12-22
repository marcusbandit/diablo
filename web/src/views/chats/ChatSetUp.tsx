import type { ChatApp, ChatApps, ChatCode } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { ScanCode } from "./ScanCode";
import { WORDS, filled } from "./words";

const W = WORDS.wizard;
/** How long a code is good for, for a browser whose clock is off. */
const CODE_MS = 600_000;

/** Walks him through one app: what he gets, each step with its exact clicks, then the code that says which account is his.
 *  A key typed here lives only in this form. */
export function ChatSetUp({ app, pairing, onChange, onClose }: { app: ChatApp; pairing: boolean; onChange: (work: () => Promise<ChatApps>) => Promise<void>; onClose: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const { name } = app;
  const [steps, setSteps] = useState(app.steps);
  /** 0 is what he gets, then one page a step, then the code. */
  const last = steps.length + 1;
  const [at, setAt] = useState(pairing ? last : 0);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [code, setCode] = useState<ChatCode | null>(null);
  const [before] = useState(app.since);
  const [paired, setPaired] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  const step = at > 0 && at < last ? steps[at - 1] : null;
  const filledIn = step ? step.fields.every((field) => values[field.key]?.trim()) : true;
  const go = (next: number) => {
    setProblem("");
    setAt(next);
  };
  useEffect(() => head.current?.focus(), [at, paired]);

  const mint = useCallback(async () => {
    setProblem("");
    try {
      const made = await hub.chatCode(app.id);
      if (here.current) setCode(made);
    } catch (e) {
      if (here.current) setProblem(errorText(e));
    }
  }, [hub, app.id]);
  /** The line opens a moment after the keys are kept, and only then a code can be used. */
  useEffect(() => {
    if (at === last && app.state === "on" && app.pairs && !code && !problem) void mint();
  }, [at, last, app.state, app.pairs, code, problem, mint]);
  useEffect(() => {
    if (at === last && app.owned && app.since !== before) setPaired(true);
  }, [at, last, app.owned, app.since, before]);
  /** A code ends by itself, or after some wrong ones, which the hub tells. The next one is made in its place. */
  const known = useRef(0);
  useEffect(() => {
    if (!code || paired) return;
    if (app.code_until === code.until) known.current = code.until;
    if (known.current === code.until && !app.code_until && app.since === before) setCode(null);
    const left = code.until * 1000 - Date.now();
    const ends = setTimeout(() => setCode(null), left > 0 && left < CODE_MS ? left : CODE_MS);
    return () => clearTimeout(ends);
  }, [code, paired, app.code_until, app.since, before]);

  const connect = async () => {
    setBusy(true);
    setProblem("");
    try {
      await onChange(() => hub.setUpChatApp(app.id, values));
      if (!here.current) return;
      setValues({});
      setCode(null);
      go(last);
    } catch (e) {
      if (here.current) setProblem(errorText(e));
    }
    if (here.current) setBusy(false);
  };
  const check = async () => {
    setBusy(true);
    setProblem("");
    try {
      const found = await hub.checkChatApp(app.id, values);
      if (!here.current) return;
      setSteps(found);
      go(at + 1);
    } catch (e) {
      if (here.current) setProblem(errorText(e));
    }
    if (here.current) setBusy(false);
  };
  const next = () => (at === steps.length ? void connect() : step?.fields.length ? void check() : go(at + 1));
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast(W.copied);
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  /** An app he links with his phone shows a code to scan before it is on, and only then the one that says whose account is his. */
  const scanning = at === last && app.scan && app.state !== "on" ? app.scan : null;
  const title = paired ? filled(W.done, { name }) : scanning ? filled(W.scan, { name }) : at === last ? filled(W.code, { name }) : filled(W.title, { name });
  const trouble = problem || (at === last && app.state === "problem" ? app.problem : "");
  return (
    <Modal label={title} className="plan-modal" onClose={() => (busy ? undefined : onClose())}>
      <form
        className="plan-form chat-form"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          if (at < last && filledIn && !busy) next();
        }}
      >
        <header>
          <h2 ref={head} tabIndex={-1}>
            {title}
          </h2>
          <button type="button" className="ghost" disabled={busy} onClick={onClose} aria-label={W.later} title={W.later}>
            <Icon name="close" size={16} />
          </button>
        </header>

        {paired ? (
          <div className="plan-body chat-done">
            <span className="chat-check">
              <Icon name="done" size={26} />
            </span>
            {app.owner ? <p>{filled(W.done_as, { owner: app.owner })}</p> : null}
          </div>
        ) : at === 0 ? (
          <div className="plan-body chat-gets">
            <div className="chat-look" aria-hidden>
              <span className="him">{W.him}</span>
              <span className="he">{W.he}</span>
            </div>
            <ul>
              {app.can.map((each) => (
                <li key={each}>
                  <Icon name="done" size={15} /> {each}
                </li>
              ))}
              {app.costs.map((each) => (
                <li key={each} className="cost">
                  <Icon name="info" size={15} /> {each}
                </li>
              ))}
            </ul>
          </div>
        ) : step ? (
          <div className="plan-body chat-step">
            <span className="chat-count">{filled(W.step, { n: at, all: steps.length })}</span>
            {step.link ? (
              <a className="button link-door" href={step.link} target="_blank" rel="noreferrer">
                {filled(WORDS.open, { name })}
                <Icon name="open" size={14} />
              </a>
            ) : null}
            <ol>
              {step.do.map((each) => (
                <li key={each}>{each}</li>
              ))}
            </ol>
            {step.copy ? (
              <button type="button" className="button link-door" onClick={() => void copy(step.copy)}>
                <Icon name="copy" size={14} /> {W.copy}
              </button>
            ) : null}
            {step.fields.map((field) =>
              field.choices ? (
                <div key={field.key} className="chat-choice" role="radiogroup" aria-label={step.do[0]}>
                  {field.choices.map((each) => (
                    <label key={each.value}>
                      <input
                        type="radio"
                        name={field.key}
                        value={each.value}
                        checked={values[field.key] === each.value}
                        disabled={busy}
                        onChange={() => {
                          setValues((before) => ({ ...before, [field.key]: each.value }));
                          setProblem("");
                        }}
                      />
                      {each.label}
                    </label>
                  ))}
                </div>
              ) : (
              <label key={field.key} className="plan-field wide">
                <span>{field.label}</span>
                <input
                  className="input mono"
                  type="password"
                  autoComplete="new-password"
                  data-1p-ignore
                  value={values[field.key] ?? ""}
                  disabled={busy}
                  onChange={(e) => {
                    const typed = e.target.value;
                    setValues((before) => ({ ...before, [field.key]: typed }));
                    setProblem("");
                  }}
                />
              </label>
              ),
            )}
          </div>
        ) : scanning ? (
          <div className="plan-body chat-scan">
            {trouble ? null : <ScanCode code={scanning.code} />}
            {trouble || !scanning.code ? null : (
              <ol>
                {scanning.do.map((each) => (
                  <li key={each}>{each}</li>
                ))}
              </ol>
            )}
            {trouble ? null : (
              <span className="chat-wait" role="status">
                <span className="chat-pulse" aria-hidden /> {scanning.code ? W.scan_waiting : W.fetching}
              </span>
            )}
          </div>
        ) : (
          <div className="plan-body chat-pair">
            {code ? (
              <button type="button" className="chat-code" onClick={() => void copy(code.code)} aria-label={`${W.copy}: ${code.code}`}>
                <span>{code.code.slice(0, 4)}</span>
                <span>{code.code.slice(4)}</span>
              </button>
            ) : null}
            {trouble ? null : (
              <span className="chat-wait" role="status">
                <span className="chat-pulse" aria-hidden /> {code ? W.waiting : WORDS.states.starting}
              </span>
            )}
          </div>
        )}

        <footer>
          {trouble ? (
            <span className="plan-problem" role="alert">
              {trouble}
            </span>
          ) : null}
          {paired ? (
            <button type="button" className="button primary" onClick={onClose}>
              {W.finish}
            </button>
          ) : scanning ? (
            trouble ? (
              <button type="button" className="button primary" onClick={() => go(0)}>
                {WORDS.again}
              </button>
            ) : null
          ) : at === last ? (
            <>
              <button type="button" className="button" disabled={app.state !== "on"} onClick={() => void mint()}>
                {W.fresh}
              </button>
              {app.link ? (
                <a className="button primary" href={app.link} target="_blank" rel="noreferrer">
                  {filled(WORDS.open, { name })} <Icon name="open" size={14} />
                </a>
              ) : null}
            </>
          ) : (
            <>
              {at ? (
                <button type="button" className="button" disabled={busy} onClick={() => go(at - 1)}>
                  {W.back}
                </button>
              ) : null}
              <button type="submit" className="button primary" disabled={!filledIn || busy}>
                {busy ? W.checking : at === 0 ? W.start : at === steps.length ? W.check : W.next}
              </button>
            </>
          )}
        </footer>
      </form>
    </Modal>
  );
}
