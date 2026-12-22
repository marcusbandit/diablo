import type { SkillList, WholeSkill } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { ForgottenCard, SkillCard } from "./SkillCard";
import { SkillInstall } from "./SkillInstall";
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
  const [form, setForm] = useState<{ key: number; skill?: WholeSkill; start: SkillDraft } | null>(null);
  const [installing, setInstalling] = useState(false);
  const asked = useRef(0);

  const tabs = useRef<HTMLDivElement>(null);
  const opening = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const found = await hub.skills();
      if (mine !== asked.current) return;
      setList(found);
      setError("");
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [hub]);
  /** One change. Its answer is the list, unless a later look at it is already under way. */
  const change = useCallback(
    async (work: () => Promise<SkillList>) => {
      const mine = ++asked.current;
      const found = await work();
      if (mine === asked.current) setList(found);
      else void reload();
    },
    [reload],
  );
  const leftList = () => tabs.current?.querySelector<HTMLElement>("[aria-selected=true]")?.focus();
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "skills" || (e.kind === "learned" && e.what === "skill") || (e.kind === "turn" && e.state === "done")) void reload();
  });

  const open = (next: { skill?: WholeSkill; start: SkillDraft }) => {
    setForm({ ...next, key: ++opening.current });
  };
  const edit = async (name: string) => {
    const mine = ++opening.current;
    try {
      const skill = await hub.skill(name);
      if (mine !== opening.current) return;
      if (skill.stamp) open({ skill, start: { name, description: skill.description, steps: skill.steps } });
      else toast(W.hidden, "fail");
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  const learned = list ? learnedOf(list) : [];
  const shipped = list ? shippedOf(list) : [];
  const gone = list?.forgotten ?? [];
  const rows = tab === "learned" ? learned : shipped;
  const choices: [Tab, string, number][] = [
    ["learned", W.tab_learned, learned.length],
    ["shipped", W.tab_shipped, shipped.length],
    ["forgotten", W.tab_forgotten, gone.length],
  ];

  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{W.title}</h1>
        <div className="skill-new">
          <button type="button" className="button" disabled={!list} onClick={() => setInstalling(true)}>
            <Icon name="down" size={15} /> {W.install}
          </button>
          <button type="button" className="button primary" disabled={!list} onClick={() => open({ start: { name: "", description: "", steps: "" } })}>
            <Icon name="add" size={15} /> {W.new}
          </button>
        </div>
      </div>

      <div className="filter-toolbar">
        <div ref={tabs} className="pill-tabs" role="tablist">
          {choices.map(([id, words, count]) => (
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
              <ForgottenCard key={skill.name} skill={skill} onChange={change} onGone={leftList} />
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
                <SkillCard key={skill.name} skill={skill} onChange={change} onGone={leftList} onEdit={() => void edit(skill.name)} />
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
                      <button type="button" className="button small" onClick={() => open({ start: idea })}>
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

      {installing ? (
        <SkillInstall
          onClose={() => setInstalling(false)}
          onSave={async (work) => {
            await change(work);
            setTab("learned");
          }}
        />
      ) : null}
      {form ? (
        <SkillForm
          key={form.key}
          skill={form.skill}
          start={form.start}
          onClose={() => setForm(null)}
          onSave={async (work) => {
            await change(work);
            setTab("learned");
          }}
        />
      ) : null}
    </div>
  );
}
