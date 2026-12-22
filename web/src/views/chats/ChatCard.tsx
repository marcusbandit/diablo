import type { ChatApp, ChatApps } from "@diablo/hub";
import { useState } from "react";
import { useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { WORDS as W, filled } from "./words";

/** One app: how it stands, and what he can change about it. */
export function ChatCard({ app, onSetUp, onChange, onDelivery }: { app: ChatApp; onSetUp: (pairing: boolean) => void; onChange: (work: () => Promise<ChatApps>) => Promise<boolean>; onDelivery: (value: string) => Promise<void> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const { id, name, state } = app;
  const on = state === "on";
  const mine = on && app.owned;
  const scanning = state === "starting" && Boolean(app.scan?.code);
  const pill = on && !app.owned ? W.unpaired : W.states[state];
  const all = app.delivery === "all";

  const work = async (job: () => Promise<unknown>) => {
    setBusy(true);
    await job();
    setBusy(false);
  };

  return (
    <article className={`nod-card plan-card chat-card ${on ? "" : "paused"}`}>
      <div className="plan-card-head skill-head">
        <div className="plan-card-open">
          <span className="plan-kind">
            <Icon name="chats" size={16} />
          </span>
          <span className="plan-card-words">
            <b className="plan-card-title">{name}</b>
            {pill || app.owner ? (
              <span className="plan-card-when">
                {pill ? <span className={`status-pill plan-state ${state === "problem" ? "fail" : "muted"}`}>{pill}</span> : null}
                {app.owner ? <span>{app.owner}</span> : null}
              </span>
            ) : null}
          </span>
        </div>
        <div className="plan-card-actions">
          {sure ? (
            <>
              <button
                type="button"
                className="button small danger"
                disabled={busy}
                onClick={() =>
                  void work(async () => {
                    const gone = await onChange(() => hub.leaveChatApp(id));
                    setSure(false);
                    if (gone) toast(filled(W.removed, { name }));
                  })
                }
              >
                {W.remove}
              </button>
              <button type="button" className="button small" autoFocus onClick={() => setSure(false)}>
                {W.keep}
              </button>
            </>
          ) : (
            <>
              {mine && app.link ? (
                <a className="button small" href={app.link} target="_blank" rel="noreferrer">
                  {filled(W.open, { name })} <Icon name="open" size={13} />
                </a>
              ) : null}
              {!mine && app.steps.length && (state !== "starting" || scanning) ? (
                <button type="button" className="button small primary" onClick={() => onSetUp(on || scanning)}>
                  {on || scanning ? W.go_on : state === "problem" ? W.again : W.set_up}
                </button>
              ) : null}
              {app.can_leave && state !== "off" ? (
                <button type="button" className="icon-btn" disabled={busy} onClick={() => setSure(true)} title={W.remove} aria-label={`${W.remove}: ${name}`}>
                  <Icon name="trash" size={16} />
                </button>
              ) : null}
            </>
          )}
        </div>
      </div>
      {app.problem || mine ? (
        <div className="plan-card-more">
          {app.problem ? (
            <p className="plan-run-error" role="status">
              {app.problem}
            </p>
          ) : null}
          {mine ? (
            <div className="chats-all">
              <span id={`chat-all-${id}`}>{W.everything}</span>
              <button type="button" className={`toggle set-switch ${all ? "on" : ""}`} role="switch" aria-checked={all} aria-labelledby={`chat-all-${id}`} disabled={busy} onClick={() => void work(() => onDelivery(all ? "replies" : "all"))}>
                <span className="knob" aria-hidden />
              </button>
            </div>
          ) : null}
          {mine && app.steps.length && app.pairs ? (
            <div className="buttons">
              <button type="button" className="button small" onClick={() => onSetUp(true)}>
                {W.other}
              </button>
            </div>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
