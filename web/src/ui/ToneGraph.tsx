import type { SaidLine, TonePoint } from "@diablo/hub";
import { beats, runs, span, steps } from "../lib/tone";

const EACH = 64;
const RISE = 46;
const ROOM = 34;
const PLOT = RISE + 2 * ROOM;

const points = (line: TonePoint[]) => line.map(([x, height]) => `${x * EACH},${ROOM + (1 - height) * RISE}`).join(" ");

/** His voice over the steps a line should take, mora by mora, with the morae that went wrong marked. */
export function ToneGraph({ line }: { line: SaidLine }) {
  return (
    <div className="tone">
      {line.phrases.map((phrase, number) => {
        const wide = span(phrase) * EACH;
        const held = beats(line, phrase);
        return (
          <svg key={number} viewBox={`0 0 ${wide} ${PLOT + 34}`} style={{ flex: `${span(phrase)} 1 0`, maxWidth: wide }} role="img" aria-label={phrase.moras.map(([kana]) => kana).join("")}>
            {phrase.off.map((at) => (
              <rect key={at} className="tone-off" x={at * EACH + 1} y={0} width={EACH - 2} height={PLOT + 34} rx={6} />
            ))}
            <polyline className="tone-target" points={points(steps(phrase))} />
            {runs(phrase.his).map((run, at) =>
              run.length > 1 ? <polyline key={at} className="tone-his" points={points(run)} /> : <circle key={at} className="tone-dot" cx={run[0][0] * EACH} cy={ROOM + (1 - run[0][1]) * RISE} r={2.5} />,
            )}
            {phrase.moras.map(([kana], at) => (
              <text key={at} className={phrase.off.includes(at) ? "tone-kana off" : "tone-kana"} x={(at + 0.5) * EACH} y={PLOT + 18}>
                {kana}
              </text>
            ))}
            {held.map((share, at) => (
              <rect key={at} className={phrase.off.includes(at) ? "tone-held off" : "tone-held"} x={(at + 0.5) * EACH - ((EACH - 12) * share) / 2} y={PLOT + 26} width={(EACH - 12) * share} height={4} rx={2} />
            ))}
          </svg>
        );
      })}
    </div>
  );
}
