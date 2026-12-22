import type { TurnNote, TurnStep } from "@diablo/hub";
import { workOf, type Work } from "../turns";

/** Steps, and what he wrote between them. `now` marks the last one as the one he is at. */
export function WorkList({ work, now, className }: { work: Work[]; now?: boolean; className?: string }) {
  return (
    <ol className={className}>
      {work.map((w, i) =>
        "note" in w ? (
          <li key={i} className="note">
            {w.note}
          </li>
        ) : (
          <li key={i} className={now && i === work.length - 1 ? "now" : ""}>
            <span className="tool">{w.tool}</span> {w.step}
          </li>
        ),
      )}
    </ol>
  );
}

export function Steps({ steps, notes }: { steps: TurnStep[]; notes: TurnNote[] }) {
  if (!steps.length && !notes.length) return null;
  const tools = [...new Set(steps.map((s) => s.tool).filter(Boolean))];
  return (
    <details className="msgsteps">
      <summary title="The steps that made this reply">
        {steps.length === 1 ? "1 step" : `${steps.length} steps`}
        {tools.length ? `: ${tools.slice(0, 4).join(", ")}` : ""}
      </summary>
      <WorkList work={workOf(steps, notes)} />
    </details>
  );
}
