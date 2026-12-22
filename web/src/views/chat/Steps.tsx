import type { Step } from "../../lib/messages";

export function Steps({ steps }: { steps: Step[] }) {
  if (!steps.length) return null;
  const tools = [...new Set(steps.map((s) => s.tool).filter(Boolean))];
  return (
    <details className="msgsteps">
      <summary title="The steps that made this reply">
        {steps.length === 1 ? "1 step" : `${steps.length} steps`}
        {tools.length ? `: ${tools.slice(0, 4).join(", ")}` : ""}
      </summary>
      <ol>
        {steps.map((s, i) => (
          <li key={i}>
            <span className="tool">{s.tool}</span> {s.step}
          </li>
        ))}
      </ol>
    </details>
  );
}
