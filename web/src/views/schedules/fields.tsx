import type { ReactNode } from "react";
import { Icon } from "../../ui/Icon";
import { LEVELS } from "../settings/words";
import { levelsOf, useModels } from "./useSchedules";
import type { Draft } from "./when";
import { WORDS } from "./words";

const F = WORDS.form;

export function Field({ label, wide, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return (
    <label className={`plan-field ${wide ? "wide" : ""}`}>
      <span>{label}</span>
      {children}
    </label>
  );
}

export function Pick({ value, on, label, onChange, children }: { value: string; on?: boolean; label?: string; onChange: (value: string) => void; children: ReactNode }) {
  return (
    <span className="plan-select">
      <select className="input" aria-label={label} value={value} disabled={on === false} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
      <Icon name="chevron" size={14} />
    </span>
  );
}

type How = { model: string; effort: string; lands: Draft["lands"]; notify: boolean };

/** How a run goes: its model and level, where the answer lands, and whether his phone rings. */
export function HowFields({ value, onChange }: { value: How; onChange: (change: Partial<How>) => void }) {
  const models = useModels();
  const levels = levelsOf(models, value.model);
  return (
    <>
      <Field label={F.model}>
        <Pick value={value.model} onChange={(model) => onChange({ model, effort: levelsOf(models, model).includes(value.effort) ? value.effort : "" })}>
          <option value="">{F.model_same}</option>
          {value.model && !models.some((m) => m.id === value.model) ? <option value={value.model}>{value.model}</option> : null}
          {models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </Pick>
      </Field>
      <Field label={F.level}>
        <Pick value={value.effort} on={levels.length > 0 || value.effort !== ""} onChange={(effort) => onChange({ effort })}>
          <option value="">{F.level_same}</option>
          {value.effort && !levels.includes(value.effort) ? <option value={value.effort}>{LEVELS[value.effort] ?? value.effort}</option> : null}
          {levels.map((level) => (
            <option key={level} value={level}>
              {LEVELS[level] ?? level}
            </option>
          ))}
        </Pick>
      </Field>
      <Field label={F.lands}>
        <Pick value={value.lands} onChange={(v) => onChange({ lands: v as Draft["lands"] })}>
          <option value="room">{F.lands_room}</option>
          <option value="history">{F.lands_history}</option>
        </Pick>
      </Field>
      <button type="button" className={`toggle plan-notify ${value.notify ? "on" : ""}`} role="switch" aria-checked={value.notify} onClick={() => onChange({ notify: !value.notify })}>
        <span className="togglelabel">{F.notify}</span>
        <span className="knob" />
      </button>
    </>
  );
}

/** What a run differs in from an ordinary one, in short words, for the open card. */
export function howWords(row: How): string[] {
  return [
    [row.model, row.effort && (LEVELS[row.effort] ?? row.effort)].filter(Boolean).join(", "),
    row.lands === "history" ? F.lands_history : "",
    row.notify ? F.notify : "",
  ].filter(Boolean);
}
