import type { SaidLine, TonePoint } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { beats, fit, runs, span, steps } from "../lib/tone";

const RISE = 46;
const ROOM = 34;
const GAP = 18;
const PLOT = RISE + 2 * ROOM;
const TALL = PLOT + 34;

/** His voice over the steps a line should take, mora by mora, with the morae that went wrong marked. */
export function ToneGraph({ line }: { line: SaidLine }) {
  const box = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(0);
  useEffect(() => {
    const seen = new ResizeObserver(([entry]) => setRoom(entry.contentRect.width));
    if (box.current) seen.observe(box.current);
    return () => seen.disconnect();
  }, []);
  const { each, kana: size } = fit(line.phrases, room, GAP);
  const points = (run: TonePoint[]) => run.map(([x, height]) => `${x * each},${ROOM + (1 - height) * RISE}`).join(" ");
  return (
    <div className="tone" ref={box} style={{ gap: GAP, minHeight: TALL }}>
      {room
        ? line.phrases.map((phrase, number) => {
            const wide = span(phrase) * each;
            const held = beats(line, phrase);
            return (
              <svg key={number} width={wide} height={TALL} role="img" aria-label={phrase.moras.map(([kana]) => kana).join("")}>
                {phrase.off.map((at) => (
                  <rect key={at} className="tone-off" x={at * each + 1} y={0} width={Math.max(0, each - 2)} height={TALL} rx={6} />
                ))}
                <polyline className="tone-target" points={points(steps(phrase))} />
                {runs(phrase.his).map((run, at) =>
                  run.length > 1 ? <polyline key={at} className="tone-his" points={points(run)} /> : <circle key={at} className="tone-dot" cx={run[0][0] * each} cy={ROOM + (1 - run[0][1]) * RISE} r={2.5} />,
                )}
                {phrase.moras.map(([kana], at) => (
                  <text key={at} className={phrase.off.includes(at) ? "tone-kana off" : "tone-kana"} style={{ fontSize: size }} x={(at + 0.5) * each} y={PLOT + 18}>
                    {kana}
                  </text>
                ))}
                {held.map((share, at) => {
                  const bar = Math.max(0, each - 12) * share;
                  return <rect key={at} className={phrase.off.includes(at) ? "tone-held off" : "tone-held"} x={(at + 0.5) * each - bar / 2} y={PLOT + 26} width={bar} height={4} rx={2} />;
                })}
              </svg>
            );
          })
        : null}
    </div>
  );
}
