import type { OrderList } from "@diablo/hub";
import { fill } from "../../lib/words";
import { Field, Pick } from "./fields";
import { EVERY, type LookDraft } from "./order";
import { WORDS } from "./words";

const L = WORDS.look;

export const everyWords = (minutes: number) =>
  minutes === 1440 ? L.day : minutes % 60 ? fill(L.minutes, { count: minutes }) : minutes === 60 ? L.hour : fill(L.hours, { count: minutes / 60 });

const label = (name: string) => name.replace(/[_-]+/g, " ").replace(/^./, (first) => first.toUpperCase());

/** Which tool of a connection a standing order looks at, what it is asked with, and how often. */
export function LookFields({ value, looks, onChange }: { value: LookDraft; looks: OrderList["looks"]; onChange: (look: LookDraft) => void }) {
  const tool = looks.tools.find((each) => each.tool === value.tool);
  const set = (change: Partial<LookDraft>) => onChange({ ...value, ...change });
  const steps = [...new Set([...EVERY, Number(value.every)])].filter((each) => each >= looks.least).sort((a, b) => a - b);
  return (
    <>
      <Field label={L.tool}>
        <Pick value={value.tool} onChange={(name) => set({ tool: name, inputs: {}, key: "" })}>
          <option value="" />
          {tool || !value.tool ? null : <option value={value.tool}>{value.tool}</option>}
          {looks.tools.map((each) => (
            <option key={each.tool} value={each.tool}>
              {each.title}
            </option>
          ))}
        </Pick>
      </Field>
      <Field label={L.every}>
        <Pick value={value.every} onChange={(every) => set({ every })}>
          {steps.map((each) => (
            <option key={each} value={each}>
              {everyWords(each)}
            </option>
          ))}
        </Pick>
      </Field>
      {(tool?.inputs ?? Object.keys(value.inputs)).map((name) => (
        <Field key={name} label={label(name)}>
          <input className="input" value={value.inputs[name] ?? ""} maxLength={500} placeholder={tool?.required.includes(name) ? "" : WORDS.order.any} onChange={(e) => set({ inputs: { ...value.inputs, [name]: e.target.value } })} />
        </Field>
      ))}
      <button type="button" className={`toggle plan-notify plan-look-changed ${value.changed ? "on" : ""}`} role="switch" aria-checked={value.changed} onClick={() => set({ changed: !value.changed })}>
        <span className="togglelabel">{L.changed}</span>
        <span className="knob" />
      </button>
    </>
  );
}
