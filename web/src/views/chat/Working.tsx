import { clock } from "../../lib/format";
import { Icon } from "../../ui/Icon";
import { turnWords, type Turn } from "../turns";

/** The turn running now, with its steps. */
export function Working({ turn, onStop }: { turn: Turn; onStop: () => void }) {
  return (
    <div className="msg assistant working" aria-live="polite">
      <span className="gutter">{clock(turn.since)}</span>
      <div className="msgbody">
        <div className="workcard">
          <div className="workhead">
            <span className="pulse" />
            <span>{turnWords(turn)}</span>
            <button type="button" className="ghost small" onClick={onStop} title="Stop this turn">
              <Icon name="stop" size={14} /> Stop
            </button>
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
