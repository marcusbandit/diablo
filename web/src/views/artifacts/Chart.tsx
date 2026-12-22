import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { amount, axis, COLOURS, runs, slices, tick, type ChartSpec } from "./content";

const HEIGHT = 380;
const TOP = 10;
const FLOOR = 28;
const CHAR = 6.6;

/** One colour for each series, never used twice: past the eighth they are grey, and the tip names them. */
const colour = (i: number) => (i < COLOURS ? `var(--art-${i + 1})` : "var(--faint)");

function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  return [box, width];
}

function Key({ names, colours, on }: { names: string[]; colours: string[]; on?: number | null }) {
  return (
    <div className="chartkey">
      {names.map((name, i) => (
        <span key={i} className={on === i ? "on" : ""}>
          <i style={{ background: colours[i] }} />
          {name}
        </span>
      ))}
    </div>
  );
}

function Tip({ x, width, title, children }: { x: number; width: number; title: string; children: ReactNode }) {
  const right = x > width / 2;
  return (
    <div className="charttip" style={right ? { right: width - x + 12 } : { left: x + 12 }}>
      <strong>{title}</strong>
      {children}
    </div>
  );
}

function Plot({ spec, width }: { spec: ChartSpec; width: number }) {
  const { type, labels, series, unit } = spec;
  const [at, setAt] = useState<number | null>(null);
  const count = labels.length;
  const all = series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  const { low, high, ticks } = axis(all, type !== "line");
  const left = Math.max(...ticks.map((t) => tick(t).length)) * CHAR + 14;
  const inner = Math.max(10, width - left - 8);
  const bottom = HEIGHT - FLOOR;
  const band = inner / count;
  const x = (i: number) => (type === "bar" ? left + band * (i + 0.5) : count === 1 ? left + inner / 2 : left + 6 + ((inner - 12) * i) / (count - 1));
  const y = (v: number) => TOP + ((high - v) / (high - low)) * (bottom - TOP);
  const zero = y(Math.min(high, Math.max(low, 0)));
  const longest = Math.min(16, Math.max(...labels.map((l) => l.length)));
  const every = Math.max(1, Math.ceil(count / Math.max(1, Math.floor(inner / (longest * CHAR + 16)))));

  const near = (px: number) => {
    const i = type === "bar" ? Math.floor((px - left) / band) : Math.round(((px - left - 6) / Math.max(1, inner - 12)) * (count - 1));
    return Math.max(0, Math.min(count - 1, i));
  };
  const onMove = (e: PointerEvent<SVGSVGElement>) => setAt(near(e.clientX - e.currentTarget.getBoundingClientRect().left));
  const onKey = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    setAt((now) => Math.max(0, Math.min(count - 1, now === null ? 0 : now + step)));
  };

  const bars = () => {
    const room = Math.min(band * 0.76, 64 * series.length);
    const gap = room / series.length > 5 ? 2 : 0;
    const wide = Math.max(0.5, room / series.length - gap);
    return series.map((s, si) =>
      s.values.map((v, i) => {
        if (v === null || v === 0) return null;
        const from = x(i) - room / 2 + si * (wide + gap) + gap / 2;
        const top = y(v);
        const r = Math.min(4, wide / 2, Math.abs(top - zero));
        const turn = v > 0 ? 1 : -1;
        return (
          <path
            key={`${si}-${i}`}
            fill={colour(si)}
            opacity={at === null || at === i ? 1 : 0.45}
            d={`M${from},${zero}V${top + r * turn}Q${from},${top} ${from + r},${top}H${from + wide - r}Q${from + wide},${top} ${from + wide},${top + r * turn}V${zero}Z`}
          />
        );
      }),
    );
  };

  const lines = () =>
    series.map((s, si) => (
      <g key={si}>
        {runs(s.values).map((run, ri) => {
          const points = run.map((i) => `${x(i)},${y(s.values[i] ?? 0)}`);
          if (run.length === 1) return <circle key={ri} cx={x(run[0])} cy={y(s.values[run[0]] ?? 0)} r={4} fill={colour(si)} />;
          return (
            <g key={ri}>
              {type === "area" ? (
                <path d={`M${x(run[0])},${zero}L${points.join("L")}L${x(run[run.length - 1])},${zero}Z`} fill={colour(si)} opacity={series.length > 1 ? 0.16 : 0.24} />
              ) : null}
              <path d={`M${points.join("L")}`} fill="none" stroke={colour(si)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            </g>
          );
        })}
      </g>
    ));

  const names = series.map((s, i) => s.name || String(i + 1));
  const said = (i: number) => `${labels[i]}: ${series.flatMap((s, si) => (s.values[i] === null ? [] : [`${series.length > 1 || s.name ? `${names[si]} ` : ""}${amount(s.values[i], unit)}`])).join(", ")}`;

  return (
    <>
      {series.length > 1 ? <Key names={names} colours={series.map((_, i) => colour(i))} /> : null}
      <div className="plot">
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label={`${series.map((s) => s.name).filter(Boolean).join(", ") || labels[0]}, ${labels[0]} to ${labels[count - 1]}`}
          tabIndex={0}
          onPointerMove={onMove}
          onPointerDown={onMove}
          onPointerLeave={() => setAt(null)}
          onBlur={() => setAt(null)}
          onKeyDown={onKey}
        >
          {ticks.map((t) => (
            <g key={t}>
              <line x1={left} x2={width - 8} y1={y(t)} y2={y(t)} className={t === 0 ? "base" : "grid"} />
              <text x={left - 8} y={y(t) + 4} textAnchor="end">
                {tick(t)}
              </text>
            </g>
          ))}
          {labels.map((label, i) =>
            i % every === 0 ? (
              <text key={i} x={x(i)} y={HEIGHT - 8} textAnchor={type !== "bar" && i === 0 && count > 1 ? "start" : type !== "bar" && i === count - 1 && count > 1 ? "end" : "middle"}>
                {label.length > 16 ? `${label.slice(0, 15)}…` : label}
              </text>
            ) : null,
          )}
          {type !== "bar" && at !== null ? <line x1={x(at)} x2={x(at)} y1={TOP} y2={bottom} className="cross" /> : null}
          {type === "bar" ? bars() : lines()}
          {type !== "bar" && at !== null
            ? series.map((s, si) => (s.values[at] === null ? null : <circle key={si} cx={x(at)} cy={y(s.values[at])} r={5} fill={colour(si)} className="dot" />))
            : null}
        </svg>
        {at !== null ? (
          <Tip x={x(at)} width={width} title={labels[at]}>
            {series.map((s, si) =>
              s.values[at] === null ? null : (
                <span key={si}>
                  <i style={{ background: colour(si) }} />
                  {s.name ? <em>{s.name}</em> : null}
                  <b>{amount(s.values[at], unit)}</b>
                </span>
              ),
            )}
          </Tip>
        ) : null}
      </div>
      <p className="artunseen" role="status">
        {at === null ? "" : said(at)}
      </p>
      <table className="artunseen">
        <thead>
          <tr>
            <td />
            {names.map((name, i) => (
              <th key={i} scope="col">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {labels.map((label, i) => (
            <tr key={i}>
              <th scope="row">{label}</th>
              {series.map((s, si) => (
                <td key={si}>{s.values[i] === null ? "" : amount(s.values[i], unit)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Pie({ spec, width }: { spec: ChartSpec; width: number }) {
  const [at, setAt] = useState<number | null>(null);
  const parts = slices(spec.labels, spec.series[0].values, W.other);
  const size = Math.min(width, 280);
  const r = size / 2 - 4;
  const total = parts.reduce((sum, s) => sum + s.value, 0);
  let before = 0;
  const shown = at === null ? null : parts[at];
  return (
    <div className="pie">
      <svg width={size} height={size} viewBox={`${-size / 2} ${-size / 2} ${size} ${size}`} role="img" aria-label={parts.map((s) => `${s.label} ${Math.round(s.share * 100)}%`).join(", ")}>
        {parts.map((s, i) => {
          const from = before * 2 * Math.PI;
          before += s.share;
          const to = before * 2 * Math.PI;
          const on = (angle: number, far: number) => `${far * Math.sin(angle)},${-far * Math.cos(angle)}`;
          const wide = s.share > 0.5 ? 1 : 0;
          const d =
            s.share > 0.9999
              ? `M0,${-r}A${r},${r} 0 1 1 0,${r}A${r},${r} 0 1 1 0,${-r}ZM0,${-r * 0.62}A${r * 0.62},${r * 0.62} 0 1 0 0,${r * 0.62}A${r * 0.62},${r * 0.62} 0 1 0 0,${-r * 0.62}Z`
              : `M${on(from, r)}A${r},${r} 0 ${wide} 1 ${on(to, r)}L${on(to, r * 0.62)}A${r * 0.62},${r * 0.62} 0 ${wide} 0 ${on(from, r * 0.62)}Z`;
          return <path key={i} d={d} fill={colour(i)} fillRule="evenodd" className="slice" opacity={at === null || at === i ? 1 : 0.4} onPointerEnter={() => setAt(i)} onPointerLeave={() => setAt(null)} />;
        })}
        <text className="pievalue" textAnchor="middle" y={shown ? 2 : 7}>
          {shown ? `${amount(Math.round(shown.share * 1000) / 10)}%` : amount(total, spec.unit)}
        </text>
        {shown ? (
          <text className="pielabel" textAnchor="middle" y={22}>
            {shown.label.length > 20 ? `${shown.label.slice(0, 19)}…` : shown.label}
          </text>
        ) : null}
      </svg>
      <ul className="pielist">
        {parts.map((s, i) => (
          <li key={i} className={at === i ? "on" : ""} onPointerEnter={() => setAt(i)} onPointerLeave={() => setAt(null)}>
            <i style={{ background: colour(i) }} />
            <span>{s.label}</span>
            <b>{amount(s.value, spec.unit)}</b>
            <em>{`${amount(Math.round(s.share * 1000) / 10)}%`}</em>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Chart({ spec }: { spec: ChartSpec }) {
  const [box, width] = useWidth();
  return (
    <div className="chart" ref={box}>
      {width > 0 ? spec.type === "pie" ? <Pie spec={spec} width={width} /> : <Plot spec={spec} width={width} /> : null}
    </div>
  );
}
