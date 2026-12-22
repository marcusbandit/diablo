import type { FoundSkill, SkillList, SkillLook } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { picked } from "./picked";
import { filled, titled } from "./titles";
import { WORDS } from "./words";

const P = WORDS.pack;
const numbered = (words: string, number: number) => words.replace("{number}", String(number));

/** Installs skills from a link, a folder or a file: first a look at all that is in there, then his yes. */
export function SkillInstall({ onClose, onSave }: { onClose: () => void; onSave: (work: () => Promise<SkillList>) => Promise<void> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [link, setLink] = useState("");
  const [look, setLook] = useState<SkillLook | null>(null);
  const [names, setNames] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const here = useRef(true);
  const first = useRef<HTMLInputElement>(null);
  const folder = useRef<HTMLInputElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const run = useRef(0);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  useEffect(() => {
    if (!look) first.current?.focus();
  }, [look]);

  const found = async (work: () => Promise<SkillLook | string>) => {
    const mine = ++run.current;
    setBusy(true);
    setProblem("");
    try {
      const got = await work();
      if (!here.current || mine !== run.current) return;
      if (typeof got === "string") setProblem(got);
      else {
        setLook(got);
        if (!got.id) setProblem(P.on_stream);
        const [only] = got.skills;
        setNames(got.skills.length === 1 && only && !only.problem && only.there !== "edited" ? [only.name] : []);
      }
    } catch (e) {
      if (here.current && mine === run.current) setProblem(errorText(e));
    }
    if (here.current && mine === run.current) setBusy(false);
  };
  const byLink = () => (link.trim() && !busy ? found(() => hub.lookAtSkills({ link: link.trim() })) : undefined);
  const byFiles = (input: HTMLInputElement) => {
    const files = [...(input.files ?? [])];
    input.value = "";
    if (files.length)
      void found(async () => {
        const sent = await picked(files);
        return !sent ? P.large : sent.length ? hub.lookAtSkills({ files: sent }) : P.empty;
      });
  };

  const install = async () => {
    if (!look || !names.length || busy) return;
    setBusy(true);
    setProblem("");
    try {
      await onSave(() => hub.installSkills(look.id, names));
      toast(names.length === 1 ? P.done : numbered(P.done_more, names.length));
      if (here.current) onClose();
    } catch (e) {
      if (!here.current) return toast(errorText(e), "fail");
      setProblem(errorText(e));
      setBusy(false);
    }
  };

  const title = look ? (look.from ? P.title_from.replace("{from}", () => look.from) : P.title_picked) : P.title;
  return (
    <Modal label={title} className="plan-modal" onClose={onClose}>
      <form
        className="plan-form"
        onSubmit={(e) => {
          e.preventDefault();
          void (look ? install() : byLink());
        }}
      >
        <header>
          <h2 className="skill-title">{title}</h2>
          <button type="button" className="ghost" onClick={onClose} aria-label={P.cancel} title={P.cancel}>
            <Icon name="close" size={16} />
          </button>
        </header>
        {look ? (
          <div className="plan-body skill-found">
            {[...look.skills].sort((a, b) => Number(!!a.problem) - Number(!!b.problem)).map((skill, i) => (
              <Found
                key={`${skill.name}:${i}`}
                skill={skill}
                alone={look.skills.length === 1}
                on={!skill.problem && names.includes(skill.name)}
                busy={busy}
                onPick={() => setNames((all) => (all.includes(skill.name) ? all.filter((name) => name !== skill.name) : [...all, skill.name]))}
              />
            ))}
          </div>
        ) : (
          <div className="plan-body">
            <label className="plan-field wide">
              <span>{P.link}</span>
              <input
                ref={first}
                className="input"
                value={link}
                placeholder="https://github.com/example/skills"
                autoComplete="off"
                spellCheck={false}
                disabled={busy}
                onChange={(e) => {
                  setLink(e.target.value);
                  setProblem("");
                }}
              />
            </label>
            <div className="plan-field wide skill-pick">
              <button type="button" className="button" disabled={busy} onClick={() => folder.current?.click()}>
                <Icon name="folder" size={15} /> {P.folder}
              </button>
              <button type="button" className="button" disabled={busy} onClick={() => file.current?.click()}>
                <Icon name="paperclip" size={15} /> {P.file}
              </button>
              <input ref={folder} type="file" hidden multiple {...{ webkitdirectory: "" }} data-pick="folder" onChange={(e) => byFiles(e.target)} />
              <input ref={file} type="file" hidden accept=".zip,.md" data-pick="file" onChange={(e) => byFiles(e.target)} />
            </div>
          </div>
        )}
        <footer>
          {problem ? (
            <span className="plan-problem" role="alert">
              {problem}
            </span>
          ) : null}
          {look ? (
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() => {
                setLook(null);
                setProblem("");
              }}
            >
              {P.back}
            </button>
          ) : (
            <button type="button" className="button" onClick={onClose}>
              {P.cancel}
            </button>
          )}
          <button type="submit" className="button primary" disabled={busy || !(look ? look.id && names.length : link.trim())}>
            {look ? (busy ? P.installing : names.length > 1 ? numbered(P.install_more, names.length) : P.install) : busy ? P.looking : P.look}
          </button>
        </footer>
      </form>
    </Modal>
  );
}

function Found({ skill, alone, on, busy, onPick }: { skill: FoundSkill; alone: boolean; on: boolean; busy: boolean; onPick: () => void }) {
  const touches = (
    [
      [P.programs, skill.touches.programs, skill.touches.more.programs],
      [P.sites, skill.touches.sites, skill.touches.more.sites],
      [P.paths, skill.touches.files, skill.touches.more.files],
      [P.tools, skill.touches.tools, skill.touches.more.tools],
    ] as const
  ).filter(([, all]) => all.length);
  return (
    <article className="skill-one">
      <label className="skill-check">
        <input type="checkbox" checked={on} disabled={busy || !!skill.problem} onChange={onPick} aria-label={filled(P.pick, skill.name)} />
        <span>
          <b>{titled(skill.name)}</b>
          {skill.problem ? <span className="status-pill fail">{P.refused}</span> : skill.there ? <span className="status-pill warn">{P[skill.there]}</span> : null}
        </span>
      </label>
      <div className="skill-tells">
        {skill.problem ? (
          <p className="plan-run-error" role="status">
            {skill.problem}
          </p>
        ) : null}
        {skill.line ? (
          <figure className="skill-line">
            <figcaption>{numbered(P.line, skill.line.number).replace("{file}", () => skill.line?.file ?? "")}</figcaption>
            <pre>{skill.line.text}</pre>
          </figure>
        ) : null}
        {skill.description ? <p>{skill.description}</p> : null}
        {skill.problem ? null : touches.length ? (
          <dl className="skill-touches">
            {touches.map(([words, all, more]) => (
              <div key={words}>
                <dt>{words}</dt>
                <dd>
                  {all.map((each) => (
                    <code key={each}>{each}</code>
                  ))}
                  {more ? <span>{numbered(P.more, more)}</span> : null}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p>{P.nothing}</p>
        )}
        {skill.steps ? (
          <details open={alone}>
            <summary>{P.text}</summary>
            <pre>{skill.steps}</pre>
            {skill.files.map((file) => (
              <details key={file.path}>
                <summary>
                  <code>{file.path}</code>
                  {file.runs ? <span className="status-pill warn">{P.runs}</span> : null}
                </summary>
                <pre>{file.text}</pre>
              </details>
            ))}
          </details>
        ) : null}
        {skill.left_out.length ? (
          <dl className="skill-touches">
            <div>
              <dt>{P.left_out}</dt>
              <dd>
                {skill.left_out.map((path) => (
                  <code key={path}>{path}</code>
                ))}
                {skill.left_more ? <span>{numbered(P.more, skill.left_more)}</span> : null}
              </dd>
            </div>
          </dl>
        ) : null}
      </div>
    </article>
  );
}
