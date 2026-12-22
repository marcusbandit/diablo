import type { SkillList, WholeSkill } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { filled } from "./titles";
import { WORDS } from "./words";

const F = WORDS.form;
export type SkillDraft = { name: string; description: string; steps: string };

/** Writes a new skill, or changes the learned one it is given. */
export function SkillForm({ skill, start, onClose, onSave }: { skill?: WholeSkill; start: SkillDraft; onClose: () => void; onSave: (work: () => Promise<SkillList>) => Promise<void> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [draft, setDraft] = useState(start);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const [leaving, setLeaving] = useState(false);
  const here = useRef(true);
  const first = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  useEffect(() => {
    here.current = true;
    first.current?.focus();
    return () => {
      here.current = false;
    };
  }, []);

  const set = (change: Partial<SkillDraft>) => {
    setDraft((d) => ({ ...d, ...change }));
    setProblem("");
    setLeaving(false);
  };
  const touched = draft.name !== start.name || draft.description !== start.description || draft.steps !== start.steps;
  const whole = [draft.name, draft.description, draft.steps].every((words) => words.trim() !== "");
  const ready = whole && (touched || !skill);
  const title = skill ? filled(F.title_edit, skill.name) : F.title_new;
  const leave = () => (touched ? setLeaving(true) : onClose());

  const save = async () => {
    if (!ready || saving) return;
    setSaving(true);
    const text = { description: draft.description, steps: draft.steps };
    try {
      await onSave(() => (skill ? hub.editSkill(skill.name, text, skill.stamp) : hub.addSkill(draft.name, text)));
      toast(WORDS.saved);
      if (here.current) onClose();
    } catch (e) {
      if (!here.current) return toast(errorText(e), "fail");
      setProblem(errorText(e));
      setSaving(false);
    }
  };

  return (
    <Modal label={title} className="plan-modal" onClose={leave}>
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
          <button type="button" className="ghost" onClick={leave} aria-label={F.cancel} title={F.cancel}>
            <Icon name="close" size={16} />
          </button>
        </header>
        <div className="plan-body">
          {skill ? null : (
            <label className="plan-field wide">
              <span>{F.name}</span>
              <input ref={first} className="input" value={draft.name} maxLength={48} onChange={(e) => set({ name: e.target.value })} />
            </label>
          )}
          <label className="plan-field wide">
            <span>{F.when}</span>
            <textarea ref={skill ? first : undefined} className="input" rows={2} value={draft.description} maxLength={400} onChange={(e) => set({ description: e.target.value })} />
          </label>
          <label className="plan-field wide">
            <span>{F.steps}</span>
            <textarea className="input" rows={10} value={draft.steps} onChange={(e) => set({ steps: e.target.value })} />
          </label>
        </div>
        {leaving ? (
          <footer>
            <span className="skill-leave" role="alert">
              {F.leave_sure}
            </span>
            <button type="button" className="button danger" onClick={onClose}>
              {F.leave}
            </button>
            <button type="button" className="button" autoFocus onClick={() => setLeaving(false)}>
              {F.stay}
            </button>
          </footer>
        ) : (
          <footer>
            {problem ? (
              <span className="plan-problem" role="alert">
                {problem}
              </span>
            ) : null}
            <button type="button" className="button" onClick={leave}>
              {F.cancel}
            </button>
            <button type="submit" className="button primary" disabled={!ready || saving}>
              {saving ? F.saving : F.save}
            </button>
          </footer>
        )}
      </form>
    </Modal>
  );
}
