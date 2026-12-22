import type { ScheduleRun } from "@diablo/hub";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { errorText } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { RunRow } from "./Runs";
import { WORDS } from "./words";

const A = WORDS.actions;

/** One button of a card. run answers the words to say when it is done, or nothing for one that only opens something. */
export type CardAct = { icon: string; label: string; run: () => Promise<string> | void };

type Props = {
  title: string;
  icon: string;
  kind: string;
  when: ReactNode;
  text: string;
  set: string[];
  paused: boolean;
  writable: boolean;
  zone: string;
  acts: CardAct[];
  remove: () => Promise<string>;
  /** The latest runs, read each time the card is open and `fresh` changed. */
  runs?: () => Promise<ScheduleRun[]>;
  /** What an open card shows between its words and its runs. */
  children?: ReactNode;
  fresh: unknown;
  onChanged: () => Promise<void>;
};

/** Something that runs without him: what it is, what he can do with it, and, opened, its words and its latest runs. */
export function PlanCard({ title, icon, kind, when, text, set, paused, writable, zone, acts, remove, runs: read, children, fresh, onChanged }: Props) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [runs, setRuns] = useState<ScheduleRun[]>([]);
  const bin = useRef<HTMLSpanElement>(null);
  const keep = () => {
    setSure(false);
    requestAnimationFrame(() => bin.current?.querySelector("button")?.focus());
  };

  useEffect(() => {
    if (!open || !read) return;
    let current = true;
    read().then((found) => current && setRuns(found), () => {});
    return () => {
      current = false;
    };
  }, [open, fresh]);

  const act = async (run: CardAct["run"]) => {
    const going = run();
    if (!going) return;
    setBusy(true);
    try {
      toast(await going);
      await onChanged();
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
      setSure(false);
    }
  };
  const button = (each: CardAct) => (
    <button key={each.label} type="button" className="icon-btn" disabled={busy || !writable} onClick={() => void act(each.run)} title={each.label} aria-label={`${each.label}: ${title}`}>
      <Icon name={each.icon} size={16} />
    </button>
  );

  return (
    <article className={`nod-card plan-card ${paused ? "paused" : ""}`}>
      <div className="plan-card-head">
        <button type="button" className="plan-card-open" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          <span className="plan-kind" title={kind}>
            <Icon name={icon} size={16} title={kind} />
          </span>
          <span className="plan-card-words">
            <b className="plan-card-title">{title}</b>
            <span className="plan-card-when">{when}</span>
          </span>
        </button>
        {sure ? (
          <div className="plan-card-actions">
            <button type="button" className="button small danger" disabled={busy} onClick={() => void act(remove)}>
              {A.delete_sure}
            </button>
            <button type="button" className="button small" autoFocus onClick={keep}>
              {A.keep}
            </button>
          </div>
        ) : (
          <div className="plan-card-actions">
            {acts.map(button)}
            <span ref={bin}>{button({ icon: "trash", label: A.delete, run: () => setSure(true) })}</span>
          </div>
        )}
      </div>
      {open ? (
        <div className="plan-card-more">
          {text ? <p className="plan-text">{text}</p> : null}
          {set.length ? (
            <div className="plan-set">
              {set.map((words) => (
                <span key={words} className="mini-tag">
                  {words}
                </span>
              ))}
            </div>
          ) : null}
          {children}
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
