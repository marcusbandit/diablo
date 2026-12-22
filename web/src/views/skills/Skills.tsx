import type { SkillList, WholeSkill } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { ForgottenCard, SkillCard } from "./SkillCard";
import { SkillForm, type SkillDraft } from "./SkillForm";
import { learnedOf, shippedOf, type Tab } from "./titles";
import { WORDS as W } from "./words";

/** What he knows how to do: what he learned, what he came with, and what he was told to forget. */
export function Skills() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [list, setList] = useState<SkillList | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("learned");
  const [form, setForm] = useState<{ skill?: WholeSkill; start: SkillDraft } | null>(null);
  const asked = useRef(0);

  const show = useCallback((found: SkillList) => {
    asked.current++;
    setList(found);
    setError("");
  }, []);
  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const found = await hub.skills();
      if (mine === asked.current) show(found);
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [hub, show]);
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "skills" || (e.kind === "learned" && e.what === "skill")) void reload();
  });

  const edit = async (name: string) => {
    try {
      const skill = await hub.skill(name);
      if (skill.stamp) setForm({ skill, start: { name, description: skill.description, steps: skill.steps } });
      else toast(W.hidden, "fail");
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  const learned = list ? learnedOf(list) : [];
  const shipped = list ? shippedOf(list) : [];
  const gone = list?.forgotten ?? [];
  const rows = tab === "learned" ? learned : shipped;
  const tabs: [Tab, string, number][] = [
    ["learned", W.tab_learned, learned.length],
    ["shipped", W.tab_shipped, shipped.length],
    ["forgotten", W.tab_forgotten, gone.length],
  ];

  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{W.title}</h1>
        <button type="button" className="button primary" disabled={!list} onClick={() => setForm({ start: { name: "", description: "", steps: "" } })}>
          <Icon name="add" size={15} /> {W.new}
        </button>
      </div>

      <div className="filter-toolbar">
        <div className="pill-tabs" role="tablist">
          {tabs.map(([id, words, count]) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} className={`pill-tab ${tab === id ? "on" : ""}`} onClick={() => setTab(id)}>
              {words}
              {count ? <span className="pill-count">{count}</span> : null}
            </button>
          ))}
        </div>
      </div>

      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : null}

      {!list ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : tab === "forgotten" ? (
        gone.length ? (
          <div className="stack-list">
            {gone.map((skill) => (
              <ForgottenCard key={skill.name} skill={skill} onChanged={show} />
            ))}
          </div>
        ) : (
          <div className="empty-card">
            <Icon name="skills" size={24} />
            <strong>{W.empty_forgotten}</strong>
          </div>
        )
      ) : (
        <>
          {rows.length ? (
            <div className="stack-list">
              {rows.map((skill) => (
                <SkillCard key={skill.name} skill={skill} onChanged={show} onEdit={() => void edit(skill.name)} />
              ))}
            </div>
          ) : null}
          {tab === "learned" && !learned.length ? (
            <>
              <div className="empty-card">
                <Icon name="skills" size={24} />
                <strong>{W.empty_learned}</strong>
              </div>
              <section className="plan-ideas">
                <div>
                  {W.ideas.map((idea) => (
                    <article key={idea.name} className="plan-idea">
                      <h3>{idea.name}</h3>
                      <p className="skill-idea">{idea.steps}</p>
                      <button type="button" className="button small" onClick={() => setForm({ start: idea })}>
                        <Icon name="add" size={13} /> {W.add_idea}
                      </button>
                    </article>
                  ))}
                </div>
              </section>
            </>
          ) : null}
        </>
      )}

      {form ? (
        <SkillForm
          skill={form.skill}
          start={form.start}
          onClose={() => setForm(null)}
          onSaved={(found) => {
            show(found);
            setTab("learned");
          }}
        />
      ) : null}
    </div>
  );
}
