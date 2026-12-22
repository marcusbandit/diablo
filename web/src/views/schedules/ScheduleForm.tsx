import type { ComingTimes, Schedule } from "@diablo/hub";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { LEVELS } from "../settings/words";
import { levelsOf, useModels } from "./useSchedules";
import { CADENCES, changeOf, dueOf, newOf, nextOn, recast, repeatOf, timed, wallNow, WEEKDAYS, weekday, whenWords, type Cadence, type Draft, type Unit } from "./when";
import { WORDS } from "./words";

const F = WORDS.form;
const UNITS: [Unit, string][] = [["m", F.minutes], ["h", F.hours], ["d", F.days]];

function Field({ label, wide, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return (
    <label className={`plan-field ${wide ? "wide" : ""}`}>
      <span>{label}</span>
      {children}
    </label>
  );
}

function Pick({ value, on, label, onChange, children }: { value: string; on?: boolean; label?: string; onChange: (value: string) => void; children: ReactNode }) {
  return (
    <span className="plan-select">
      <select className="input" aria-label={label} value={value} disabled={on === false} onChange={(e) => onChange(e.target.value)}>
        {children}
      </select>
      <Icon name="chevron" size={14} />
    </span>
  );
}

/** Adds a schedule, or changes the one it is given. */
export function ScheduleForm({ row, start, zone, onClose, onSaved }: { row?: Schedule; start: Draft; zone: string; onClose: () => void; onSaved: () => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const models = useModels();
  const [draft, setDraft] = useState(start);
  const [chosen, setChosen] = useState(Boolean(row) || start.text !== "");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const text = useRef<HTMLTextAreaElement>(null);
  const day = useRef(weekday(start.date));
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    text.current?.focus();
    return () => {
      here.current = false;
    };
  }, []);
  const set = (change: Partial<Draft>) => {
    setDraft((d) => ({ ...d, ...change }));
    setProblem("");
  };

  const change = useMemo(() => (row ? changeOf(start, draft) : null), [row, start, draft]);
  const retimed = !row || dueOf(draft) !== dueOf(start) || repeatOf(draft) !== repeatOf(start);
  const { coming, wrong } = useComing(draft, retimed, row?.id, change?.due);
  const ready = draft.text.trim() !== "" && (!retimed || (timed(draft) && !wrong)) && (!change || Object.keys(change).length > 0);

  const setKind = (kind: Draft["kind"]) => set(chosen ? { kind } : { kind, cadence: kind === "message" ? "none" : "daily" });
  const setCadence = (cadence: Cadence) => {
    setChosen(true);
    set(recast(draft, cadence, day.current, wallNow(zone)));
  };
  const setDate = (date: string) => {
    if (date) day.current = weekday(date);
    set({ date });
  };
  const setWeekday = (picked: number) => setDate(nextOn(picked, draft.time, wallNow(zone)));
  const setTime = (time: string) => set({ time, ...(draft.cadence === "weekly" && time ? { date: nextOn(weekday(draft.date), time, wallNow(zone)) } : {}) });

  const save = async () => {
    if (!ready || saving) return;
    setSaving(true);
    try {
      if (row && change) await hub.changeSchedule(row.id, change);
      else await hub.addSchedule(newOf(draft));
      toast(WORDS.toasts.saved);
      onSaved();
      if (here.current) onClose();
    } catch (e) {
      if (!here.current) return toast(errorText(e), "fail");
      setProblem(errorText(e));
      setSaving(false);
    }
  };

  const title = row ? F.title_edit : F.title_new;
  const dated = draft.cadence === "none" || draft.cadence === "every";
  const clocked = draft.cadence !== "cron" && draft.cadence !== "manual";
  const works = draft.kind !== "remind";
  const levels = levelsOf(models, draft.model);
  const next = retimed && !wrong && draft.cadence !== "none" ? (coming?.next ?? []) : [];

  return (
    <Modal label={title} className="plan-modal" onClose={onClose}>
      <form
        className="plan-form"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) void save();
        }}
      >
        <header>
          <h2>{title}</h2>
          <button type="button" className="ghost" onClick={onClose} aria-label={F.cancel} title={F.cancel}>
            <Icon name="close" size={16} />
          </button>
        </header>
        <div className="plan-body">
          {row ? null : (
            <div className="pill-tabs plan-kinds" role="group">
              {(["task", "message"] as const).map((kind) => (
                <button key={kind} type="button" className={`pill-tab ${draft.kind === kind ? "on" : ""}`} aria-pressed={draft.kind === kind} onClick={() => setKind(kind)}>
                  <Icon name={kind === "task" ? "tasks" : "chat"} size={14} />
                  {kind === "task" ? F.kind_task : F.kind_message}
                </button>
              ))}
            </div>
          )}
          <Field label={draft.kind === "task" ? F.task_text : F.message_text} wide>
            <textarea ref={text} className="input" rows={4} value={draft.text} maxLength={8000} onChange={(e) => set({ text: e.target.value })} />
          </Field>
          {works ? (
            <Field label={F.name} wide>
              <input className="input" value={draft.name} maxLength={80} onChange={(e) => set({ name: e.target.value })} />
            </Field>
          ) : null}

          <Field label={F.repeats}>
            <Pick value={draft.cadence} onChange={(v) => setCadence(v as Cadence)}>
              {CADENCES.map((c) => (
                <option key={c} value={c}>
                  {WORDS.repeats[c]}
                </option>
              ))}
            </Pick>
          </Field>
          {draft.cadence === "every" ? (
            <Field label={F.every}>
              <span className="plan-pair">
                <input className="input" type="number" min={1} value={draft.every} onChange={(e) => set({ every: e.target.value })} />
                <Pick label={F.unit} value={draft.unit} onChange={(v) => set({ unit: v as Unit })}>
                  {UNITS.map(([unit, words]) => (
                    <option key={unit} value={unit}>
                      {words}
                    </option>
                  ))}
                </Pick>
              </span>
            </Field>
          ) : null}
          {draft.cadence === "weekly" ? (
            <Field label={F.weekday}>
              <Pick value={String(weekday(draft.date))} onChange={(v) => setWeekday(Number(v))}>
                {WEEKDAYS.map((day, i) => (
                  <option key={day} value={i}>
                    {day}
                  </option>
                ))}
              </Pick>
            </Field>
          ) : null}
          {draft.cadence === "cron" ? (
            <Field label={F.cron}>
              <input className="input mono" value={draft.cron} spellCheck={false} onChange={(e) => set({ cron: e.target.value })} />
            </Field>
          ) : null}
          {dated ? (
            <Field label={draft.cadence === "every" ? F.first : F.date}>
              <input className="input" type="date" value={draft.date} onChange={(e) => setDate(e.target.value)} />
            </Field>
          ) : null}
          {clocked ? (
            <Field label={F.time}>
              <input className="input" type="time" value={draft.time} onChange={(e) => setTime(e.target.value)} />
            </Field>
          ) : null}

          {next.length || (wrong && retimed) ? (
            <div className={`plan-next ${wrong ? "wrong" : ""}`} aria-live="polite">
              {wrong ? (
                <span>{sentence(wrong)}</span>
              ) : (
                <>
                  <b>{next.length > 1 ? F.next : F.first}</b>
                  {next.map((each) => (
                    <span key={each} className="mini-tag">
                      {whenWords(new Date(each), zone)}
                    </span>
                  ))}
                </>
              )}
            </div>
          ) : null}

          {works ? (
            <>
              <Field label={F.model}>
                <Pick
                  value={draft.model}
                  onChange={(model) => set({ model, effort: levelsOf(models, model).includes(draft.effort) ? draft.effort : "" })}
                >
                  <option value="">{F.model_same}</option>
                  {draft.model && !models.some((m) => m.id === draft.model) ? <option value={draft.model}>{draft.model}</option> : null}
                  {models.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.name}
                    </option>
                  ))}
                </Pick>
              </Field>
              <Field label={F.level}>
                <Pick value={draft.effort} on={levels.length > 0 || draft.effort !== ""} onChange={(effort) => set({ effort })}>
                  <option value="">{F.level_same}</option>
                  {draft.effort && !levels.includes(draft.effort) ? <option value={draft.effort}>{LEVELS[draft.effort] ?? draft.effort}</option> : null}
                  {levels.map((level) => (
                    <option key={level} value={level}>
                      {LEVELS[level] ?? level}
                    </option>
                  ))}
                </Pick>
              </Field>
              <Field label={F.lands}>
                <Pick value={draft.lands} onChange={(v) => set({ lands: v as Draft["lands"] })}>
                  <option value="room">{F.lands_room}</option>
                  <option value="history">{F.lands_history}</option>
                </Pick>
              </Field>
              <button type="button" className={`toggle plan-notify ${draft.notify ? "on" : ""}`} role="switch" aria-checked={draft.notify} onClick={() => set({ notify: !draft.notify })}>
                <span className="togglelabel">{F.notify}</span>
                <span className="knob" />
              </button>
            </>
          ) : null}
        </div>
        <footer>
          {problem ? <span className="plan-problem" role="alert">{sentence(problem)}</span> : null}
          <button type="button" className="button" onClick={onClose}>
            {F.cancel}
          </button>
          <button type="submit" className="button primary" disabled={!ready || saving}>
            {saving ? F.saving : F.save}
          </button>
        </footer>
      </form>
    </Modal>
  );
}

export function sentence(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The next times of what the form holds, or of the change it makes to a stored one, as the reminder service works them out, or why they do not fit. */
function useComing(draft: Draft, asked: boolean, id?: number, moved?: string): { coming: ComingTimes | null; wrong: string } {
  const { hub } = useHub();
  const [found, setFound] = useState<{ coming: ComingTimes | null; wrong: string }>({ coming: null, wrong: "" });
  const due = !asked || !timed(draft) ? null : id === undefined ? dueOf(draft) : (moved ?? "");
  const repeat = repeatOf(draft);
  useEffect(() => {
    if (due === null) {
      setFound({ coming: null, wrong: "" });
      return;
    }
    let current = true;
    const wait = setTimeout(() => {
      hub.comingTimes(due, repeat, 3, id).then(
        (coming) => current && setFound({ coming, wrong: "" }),
        (e) => current && setFound({ coming: null, wrong: (e as { status?: number }).status === 400 ? errorText(e) : "" }),
      );
    }, 250);
    return () => {
      current = false;
      clearTimeout(wait);
    };
  }, [hub, due, repeat, id]);
  return found;
}
