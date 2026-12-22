import type { Schedule, ScheduleRun } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { RunRow, StatePill } from "./Runs";
import { LEVEL_WORDS } from "./useSchedules";
import { repeatsWords, whenWords } from "./when";
import { WORDS } from "./words";

const A = WORDS.actions;
export const KIND_ICON = { task: "tasks", message: "chat", remind: "alarm" } as const;
type Act = "pause" | "resume" | "run" | "delete";
const DONE: Record<Act, string> = { pause: WORDS.toasts.paused, resume: WORDS.toasts.resumed, run: WORDS.toasts.started, delete: WORDS.toasts.deleted };

export function ScheduleCard({ row, zone, writable, onEdit, onChanged }: { row: Schedule; zone: string; writable: boolean; onEdit: () => void; onChanged: () => Promise<void> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const bin = useRef<HTMLSpanElement>(null);
  const keep = () => {
    setSure(false);
    requestAnimationFrame(() => bin.current?.querySelector("button")?.focus());
  };
  const [runs, setRuns] = useState<ScheduleRun[]>([]);

  useEffect(() => {
    if (!open) return;
    let current = true;
    hub.scheduleRuns({ schedule: row.id, limit: 10 }).then((found) => current && setRuns(found), () => {});
    return () => {
      current = false;
    };
  }, [hub, open, row]);

  const act = async (what: Act) => {
    setBusy(true);
    try {
      await hub.actOnSchedule(row.id, what);
      toast(DONE[what]);
      await onChanged();
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
      setSure(false);
    }
  };

  const paused = row.status === "paused";
  const broken = row.status === "broken";
  const set = [
    [row.model, row.effort && (LEVEL_WORDS[row.effort] ?? row.effort)].filter(Boolean).join(", "),
    row.lands === "history" ? WORDS.form.lands_history : "",
    row.notify ? WORDS.form.notify : "",
  ].filter(Boolean);
  const last = row.last && row.last.state !== "done" ? row.last : null;
  const button = (icon: string, label: string, run: () => void) => (
    <button type="button" className="icon-btn" disabled={busy || !writable} onClick={run} title={label} aria-label={`${label}: ${row.title}`}>
      <Icon name={icon} size={16} />
    </button>
  );

  return (
    <article className={`nod-card plan-card ${paused ? "paused" : ""}`}>
      <div className="plan-card-head">
        <button type="button" className="plan-card-open" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          <span className="plan-kind" title={WORDS.kinds[row.kind]}>
            <Icon name={KIND_ICON[row.kind]} size={16} title={WORDS.kinds[row.kind]} />
          </span>
          <span className="plan-card-words">
            <b className="plan-card-title">{row.title}</b>
            <span className="plan-card-when">
              {row.next && !paused ? <span className="plan-card-next">{whenWords(new Date(row.next), zone)}</span> : null}
              {row.recurrence !== "none" || !row.next || paused ? <span>{repeatsWords(row)}</span> : null}
              {broken ? <StatePill state="failed" /> : last ? <StatePill state={last.state} /> : null}
            </span>
          </span>
        </button>
        {sure ? (
          <div className="plan-card-actions">
            <button type="button" className="button small danger" disabled={busy} onClick={() => void act("delete")}>
              {A.delete_sure}
            </button>
            <button type="button" className="button small" autoFocus onClick={keep}>
              {A.keep}
            </button>
          </div>
        ) : (
          <div className="plan-card-actions">
            {broken ? null : button("play", A.run, () => void act("run"))}
            {broken ? null : paused ? button("clock", A.resume, () => void act("resume")) : button("pause", A.pause, () => void act("pause"))}
            {broken ? null : button("edit", A.edit, onEdit)}
            <span ref={bin}>{button("trash", A.delete, () => setSure(true))}</span>
          </div>
        )}
      </div>
      {open ? (
        <div className="plan-card-more">
          <p className="plan-text">{row.text}</p>
          {set.length ? (
            <div className="plan-set">
              {set.map((words) => (
                <span key={words} className="mini-tag">
                  {words}
                </span>
              ))}
            </div>
          ) : null}
          {runs.length ? (
            <ul className="plan-runs">
              {runs.map((run) => (
                <RunRow key={run.id} run={run} zone={zone} />
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
