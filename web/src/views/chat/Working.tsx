import { clock } from "../../lib/format";
import { turnWords, type Turn } from "../turns";

/** The turn running now, with its steps. */
export function Working({ turn }: { turn: Turn }) {
  return (
    <div className="msg assistant working" aria-live="polite">
      <span className="gutter">{clock(turn.since)}</span>
      <div className="msgbody">
        <div className="workcard">
          <div className="workhead">
            <span className="pulse" />
            <span>{turnWords(turn)}</span>
          </div>
          {turn.steps.length ? (
            <ol className="worksteps">
              {turn.steps.map((s, i) => (
                <li key={i} className={i === turn.steps.length - 1 ? "now" : ""}>
                  <span className="tool">{s.tool}</span> {s.step}
                </li>
              ))}
            </ol>
          ) : null}
        </div>
      </div>
    </div>
  );
}
