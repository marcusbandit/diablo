import { useState } from "react";
import { str } from "../lib/format";
import { arr, Card, type BlockProps } from "./core";
import { converted, plainRate } from "./pure";

/** A build: its name, its version and a few facts. */
export function Build({ block }: BlockProps) {
  const facts = arr<unknown>(block.facts).map(str).filter(Boolean);
  const version = str(block.version);
  return (
    <Card block={block} title={str(block.title) || "Build"} tone="var(--t-git)" right={version ? <span className="mono">{version}</span> : null}>
      {facts.length ? (
        <ul className="rows">
          {facts.map((fact, i) => (
            <li key={i} className="row static">
              <span className="rowtext">
                <span className="rowtitle">{fact}</span>
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

/** Two amounts tied by a rate; typing in one fills the other. A rate that is not a plain number is only shown. */
export function Converter({ block }: BlockProps) {
  const a = str(block.a);
  const b = str(block.b);
  const rate = plainRate(str(block.rate));
  const [typed, setTyped] = useState<{ side: "a" | "b"; text: string }>({ side: "a", text: "1" });
  const title = str(block.title) || `${a} to ${b}`;
  if (rate === null)
    return (
      <Card block={block} title={title} className="flush">
        <div className="readout">
          <div className="cell">
            <span className="v">{str(block.rate)}</span>
            <span className="k">{`${a} to ${b}`}</span>
          </div>
        </div>
      </Card>
    );
  const shown = (side: "a" | "b") => (typed.side === side ? typed.text : converted(typed.text, side === "b" ? rate : 1 / rate));
  return (
    <Card block={block} title={title} >
      <div className="converter">
        {(["a", "b"] as const).map((side) => (
          <label key={side}>
            <input inputMode="decimal" value={shown(side)} onChange={(e) => setTyped({ side, text: e.target.value })} />
            <span>{side === "a" ? a : b}</span>
          </label>
        ))}
      </div>
      <p className="converterrate">{`1 ${a} = ${str(block.rate)} ${b}`}</p>
    </Card>
  );
}
