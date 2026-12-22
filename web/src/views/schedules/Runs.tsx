import type { RunState, ScheduleRun, WholeRun } from "@diablo/hub";
import { useEffect, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { routeHash } from "../../lib/route";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Markdown } from "../../ui/Markdown";
import { Steps } from "../chat/Steps";
import { sentence } from "./ScheduleForm";
import { plainLine, whenWords } from "./when";
import { WORDS } from "./words";

const S = WORDS.states;
const TONE: Record<RunState, string> = {
  running: "info", waiting: "muted", retry: "warn", needs_input: "warn", done: "good", failed: "fail", did_not_run: "muted",
};

export function StatePill({ state }: { state: RunState }) {
  return <span className={`status-pill plan-state ${TONE[state]}`}>{S[state]}</span>;
}

/** What went differently from an ordinary run, in short words. */
function oddities(run: ScheduleRun, zone: string): string[] {
  return [
    run.manual ? S.by_hand : "",
    run.late ? S.late : "",
    run.missed > 0 ? fill(S.caught_up, { count: run.missed }) : "",
    run.state === "retry" && run.next_try ? fill(S.retry_at, { time: whenWords(new Date(run.next_try * 1000), zone).split(" at ")[1] ?? "" }) : "",
  ].filter(Boolean);
}

/** One run; a click shows all of what it said. titled: with the name of its schedule, for a list of many. */
export function RunRow({ run, zone, titled }: { run: ScheduleRun; zone: string; titled?: boolean }) {
  const { hub } = useHub();
  const [open, setOpen] = useState(false);
  const [whole, setWhole] = useState<WholeRun | null>(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    if (!open || run.kind === "remind") return;
    let current = true;
    setProblem("");
    hub.scheduleRun(run.id).then((found) => current && setWhole(found), (e) => current && setProblem(errorText(e)));
    return () => {
      current = false;
    };
  }, [hub, open, run.id, run.kind, run.state]);

  const when = whenWords(new Date((run.started ?? run.due) * 1000), zone);
  const error = run.error ? sentence(run.error) : "";
  const more = run.kind !== "remind" && (run.reply !== "" || run.message !== null || run.state === "done" || run.state === "failed");
  return (
    <li className={`plan-run ${open ? "open" : ""}`}>
      <button type="button" className="plan-run-head" aria-expanded={more ? open : undefined} disabled={!more} onClick={() => setOpen((o) => !o)}>
        <StatePill state={run.state} />
        {titled ? <b className="plan-run-title">{run.title}</b> : null}
        <span className="plan-run-when">{when}</span>
        {oddities(run, zone).map((words) => (
          <span key={words} className="mini-tag">
            {words}
          </span>
        ))}
        {more ? <Icon name="chevron" size={14} /> : null}
      </button>
      {run.because ? <p className="plan-run-line plan-run-because">{run.because}</p> : null}
      {open ? (
        <div className="plan-run-whole">
          {error ? <p className="plan-run-error">{error}</p> : null}
          {problem ? <p className="plan-run-error">{sentence(problem)}</p> : null}
          {whole?.reply ? <Markdown source={whole.reply} /> : null}
          {whole?.steps.length ? <Steps steps={whole.steps} notes={[]} /> : null}
          {run.message ? (
            <a className="button small" href={routeHash({ view: "section", id: "diablo", at: run.message })}>
              <Icon name="open" size={13} /> {WORDS.actions.open_room}
            </a>
          ) : null}
        </div>
      ) : error || run.reply ? (
        <p className="plan-run-line">{error || plainLine(run.reply)}</p>
      ) : null}
    </li>
  );
}
