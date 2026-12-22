import type { ForgottenSkill, Skill, SkillList, WholeSkill } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Markdown } from "../../ui/Markdown";
import { filled, titled } from "./titles";
import { WORDS as W } from "./words";

type Change = (work: () => Promise<SkillList>) => Promise<void>;

/** Runs one change of a card at a time. */
function useChange(onChange: Change) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const change = async (work: () => Promise<SkillList>, done?: { words: string; then: () => void }) => {
    setBusy(true);
    try {
      await onChange(work);
      if (done) toast(done.words);
      done?.then();
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };
  return { busy, change };
}

export function SkillCard({ skill, onChange, onGone, onEdit }: { skill: Skill; onChange: Change; onGone: () => void; onEdit: () => void }) {
  const { hub } = useHub();
  const { busy, change } = useChange(onChange);
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const [whole, setWhole] = useState<WholeSkill | null>(null);
  const [problem, setProblem] = useState("");
  const bin = useRef<HTMLSpanElement>(null);
  const title = titled(skill.name);

  useEffect(() => {
    if (!open) return;
    let current = true;
    hub.skill(skill.name).then(
      (found) => {
        if (!current) return;
        setWhole(found);
        setProblem("");
      },
      (e) => current && setProblem(errorText(e)),
    );
    return () => {
      current = false;
    };
  }, [hub, open, skill]);

  return (
    <article className={`nod-card plan-card ${skill.on ? "" : "paused"}`}>
      <div className="plan-card-head skill-head">
        <button type="button" className="plan-card-open" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          <span className="plan-kind">
            <Icon name="skills" size={16} />
          </span>
          <span className="plan-card-words">
            <b className="plan-card-title">{title}</b>
          </span>
        </button>
        {sure ? (
          <div className="plan-card-actions">
            <button type="button" className="button small danger" disabled={busy} onClick={() => void change(() => hub.forgetSkill(skill.name), { words: W.forgotten, then: onGone })}>
              {W.forget_sure}
            </button>
            <button
              type="button"
              className="button small"
              autoFocus
              onClick={() => {
                setSure(false);
                requestAnimationFrame(() => bin.current?.querySelector("button")?.focus());
              }}
            >
              {W.keep}
            </button>
          </div>
        ) : (
          <div className="plan-card-actions">
            {skill.learned ? (
              <>
                <button type="button" className="icon-btn" disabled={busy} onClick={onEdit} title={W.edit} aria-label={`${W.edit}: ${title}`}>
                  <Icon name="edit" size={16} />
                </button>
                <span ref={bin}>
                  <button type="button" className="icon-btn" disabled={busy} onClick={() => setSure(true)} title={W.forget} aria-label={`${W.forget}: ${title}`}>
                    <Icon name="trash" size={16} />
                  </button>
                </span>
              </>
            ) : null}
            <button
              type="button"
              className={`toggle skill-switch ${skill.on ? "on" : ""}`}
              role="switch"
              aria-checked={skill.on}
              aria-label={filled(W.switch, skill.name)}
              disabled={busy}
              onClick={() => void change(() => hub.switchSkill(skill.name, !skill.on))}
            >
              <span className="knob" aria-hidden />
            </button>
          </div>
        )}
      </div>
      {open ? (
        <div className="plan-card-more">
          {problem ? <p className="plan-run-error">{problem}</p> : null}
          {whole ? (
            <>
              <section className="skill-part">
                <h3>{W.when}</h3>
                <p className="plan-text">{whole.description}</p>
              </section>
              <section className="skill-part">
                <h3>{W.steps}</h3>
                <Markdown source={whole.steps} />
              </section>
              {whole.files.length ? (
                <section className="skill-part">
                  <h3>{W.files}</h3>
                  <p className="skill-paths">{whole.files.join("\n")}</p>
                </section>
              ) : null}
              {whole.from ? (
                <section className="skill-part">
                  <h3>{W.from}</h3>
                  <p className="skill-paths">{whole.from}</p>
                </section>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

export function ForgottenCard({ skill, onChange, onGone }: { skill: ForgottenSkill; onChange: Change; onGone: () => void }) {
  const { hub } = useHub();
  const { busy, change } = useChange(onChange);
  return (
    <article className="nod-card plan-card paused">
      <div className="plan-card-head skill-head">
        <div className="plan-card-open">
          <span className="plan-kind">
            <Icon name="skills" size={16} />
          </span>
          <span className="plan-card-words">
            <b className="plan-card-title">{titled(skill.name)}</b>
          </span>
        </div>
        <div className="plan-card-actions">
          <button type="button" className="button small" disabled={busy} onClick={() => void change(() => hub.restoreSkill(skill.name), { words: W.restored, then: onGone })}>
            <Icon name="retry" size={13} /> {W.restore}
          </button>
        </div>
      </div>
    </article>
  );
}
