import type { Connection, ConnectionTool, Gate } from "@diablo/hub";
import { useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { GATES, named, shared, whereOf } from "./lists";
import { WORDS as W } from "./words";

const TONES: Partial<Record<Connection["state"], string>> = { waiting: "warn", unanswered: "warn", problem: "fail", new: "info", off: "muted" };

function GatePick({ label, gate, busy, onPick }: { label: string; gate: Gate | ""; busy: boolean; onPick: (gate: Gate) => void }) {
  return (
    <span className="plan-select link-gate" data-gate={gate}>
      <select className="input" aria-label={label} value={gate} disabled={busy} onChange={(e) => onPick(e.target.value as Gate)}>
        {gate ? null : (
          <option value="" disabled>
            {W.mixed}
          </option>
        )}
        {GATES.map((g) => (
          <option key={g} value={g}>
            {W.gates[g]}
          </option>
        ))}
      </select>
      <Icon name="chevron" size={13} />
    </span>
  );
}

function ToolRow({ tool, busy, onPick }: { tool: ConnectionTool; busy: boolean; onPick: (gate: Gate) => void }) {
  const [open, setOpen] = useState(false);
  const words = (
    <>
      <span>{tool.title}</span>
      {tool.changed ? <span className="status-pill warn plan-state">{W.changed}</span> : null}
    </>
  );
  return (
    <li className="link-tool">
      <div>
        {tool.description ? (
          <button type="button" className="link-tool-name" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {words}
            <Icon name="chevron" size={12} />
          </button>
        ) : (
          <span className="link-tool-name">{words}</span>
        )}
        <GatePick label={named(W.gate_of, tool.title)} gate={tool.gate} busy={busy} onPick={onPick} />
      </div>
      {open ? <p className="plan-text">{tool.description}</p> : null}
    </li>
  );
}

export function ConnectionCard({ connection, onChange, onGone, onEdit, onSignIn }: { connection: Connection; onChange: (work: () => Promise<Connection[]>) => Promise<Connection[]>; onGone: () => void; onEdit: () => void; onSignIn: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const bin = useRef<HTMLSpanElement>(null);
  const card = useRef<HTMLElement>(null);
  const { id, name, state, tools } = connection;
  const asking = state === "waiting" || state === "unanswered";

  const change = async (work: () => Promise<Connection[]>, done?: (found: Connection[]) => void) => {
    setBusy(true);
    try {
      const found = await onChange(work);
      done?.(found);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };
  const stay = () => requestAnimationFrame(() => card.current?.querySelector<HTMLElement>(".plan-card-open:enabled, .plan-card-more button:enabled")?.focus());
  const answer = (choice: number) =>
    change(
      async () => {
        await hub.answerQuestion(connection.question, { choices: [choice] });
        return hub.connections();
      },
      () => (choice ? onGone() : stay()),
    );
  const pick = (picked: ConnectionTool[], gate: Gate) => void change(() => hub.gateTools(id, picked, gate));

  return (
    <article ref={card} className={`nod-card plan-card ${connection.enabled || asking ? "" : "paused"}`}>
      <div className="plan-card-head skill-head">
        <button type="button" className="plan-card-open" aria-expanded={open || asking} disabled={asking} onClick={() => setOpen((o) => !o)}>
          <span className="plan-kind">
            <Icon name={connection.kind === "stdio" ? "code" : "connections"} size={16} />
          </span>
          <span className="plan-card-words">
            <b className="plan-card-title">{name}</b>
            <span className="plan-card-when">
              {W.states[state] ? <span className={`status-pill plan-state ${TONES[state] ?? "muted"}`}>{W.states[state]}</span> : null}
              {tools.length ? <span>{W.tools(tools.length)}</span> : null}
            </span>
          </span>
        </button>
        {sure ? (
          <div className="plan-card-actions">
            <button
              type="button"
              className="button small danger"
              disabled={busy}
              onClick={() =>
                void change(
                  () => hub.removeConnection(id),
                  () => {
                    toast(W.removed);
                    onGone();
                  },
                )
              }
            >
              {W.remove_sure}
            </button>
            <button
              type="button"
              className="button small"
              autoFocus
              onClick={() => {
                setSure(false);
                requestAnimationFrame(() => bin.current?.querySelector("button")?.focus());
              }}
            >
              {W.keep}
            </button>
          </div>
        ) : (
          <div className="plan-card-actions">
            {asking ? null : (
              <button type="button" className="icon-btn" disabled={busy} onClick={onEdit} title={W.edit} aria-label={`${W.edit}: ${name}`}>
                <Icon name="edit" size={16} />
              </button>
            )}
            {state === "waiting" ? null : (
              <span ref={bin}>
                <button type="button" className="icon-btn" disabled={busy} onClick={() => setSure(true)} title={W.remove} aria-label={`${W.remove}: ${name}`}>
                  <Icon name="trash" size={16} />
                </button>
              </span>
            )}
            {asking ? null : (
              <button
                type="button"
                className={`toggle skill-switch ${connection.enabled ? "on" : ""}`}
                role="switch"
                aria-checked={connection.enabled}
                aria-label={named(W.switch, name)}
                disabled={busy}
                onClick={() => void change(() => hub.changeConnection(id, { enabled: !connection.enabled }))}
              >
                <span className="knob" aria-hidden />
              </button>
            )}
          </div>
        )}
      </div>
      {open || asking ? (
        <div className="plan-card-more">
          <code className="link-where">{whereOf(connection)}</code>
          {connection.problem ? (
            <p className="plan-run-error" role="status">
              {connection.problem}
            </p>
          ) : null}
          {state === "waiting" ? (
            <div className="buttons">
              <button type="button" className="button primary small" disabled={busy} onClick={() => void answer(0)}>
                {connection.kind === "stdio" ? W.run : W.add_idea}
              </button>
              <button type="button" className="button small" disabled={busy} onClick={() => void answer(1)}>
                {W.leave}
              </button>
            </div>
          ) : state === "unanswered" ? (
            <div className="buttons">
              <button type="button" className="button small" disabled={busy} onClick={() => void change(() => hub.askConnection(id), stay)}>
                {W.ask_again}
              </button>
            </div>
          ) : (
            <>
              {tools.length ? (
                <ul className="link-tools">
                  {tools.length > 1 ? (
                    <li className="link-tool all">
                      <div>
                        <span className="link-tool-name">{W.all_tools}</span>
                        <GatePick
                          label={named(W.gate_of, W.all_tools)}
                          gate={shared(tools)}
                          busy={busy}
                          onPick={(gate) => pick(tools, gate)}
                        />
                      </div>
                    </li>
                  ) : null}
                  {tools.map((tool) => (
                    <ToolRow key={tool.tool} tool={tool} busy={busy} onPick={(gate) => pick([tool], gate)} />
                  ))}
                </ul>
              ) : state === "on" ? (
                <p className="plan-text">{W.no_tools}</p>
              ) : null}
              <div className="buttons">
                {connection.signed_out ? (
                  <button type="button" className="button primary small" disabled={busy} onClick={onSignIn}>
                    {W.sign_in}
                  </button>
                ) : null}
                <button
                  type="button"
                  className="button small"
                  disabled={busy || !connection.enabled}
                  onClick={() =>
                    void change(
                      () => hub.checkConnection(id),
                      (found) => found.find((c) => c.id === id)?.state === "on" && toast(W.works),
                    )
                  }
                >
                  <Icon name="retry" size={13} /> {W.check}
                </button>
              </div>
            </>
          )}
        </div>
      ) : null}
    </article>
  );
}
