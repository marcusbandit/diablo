import type { MemoryDetail, MemoryFact, MemoryReason } from "@diablo/hub";
import { useEffect, useState } from "react";
import { excerpt } from "../../lib/find";
import { ago, day, fullDate } from "../../lib/format";
import { errorText, useHub } from "../../lib/hub";
import { routeHash } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { tagsIn } from "./facts";

const W = WORDS.memory;

/** One fact: how he came to hold it, the lines it came from, and what can be done with it. */
export function FactCard({
  fact,
  onChanged,
  onOpen,
  onBack,
}: {
  fact: MemoryFact;
  onChanged: () => void;
  onOpen: (id: number) => void;
  onBack: () => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const [detail, setDetail] = useState<MemoryDetail | null>(null);
  const [reasons, setReasons] = useState<MemoryReason[]>([]);
  const [mode, setMode] = useState<"view" | "edit" | "forget">("view");
  const [text, setText] = useState("");
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);

  // The list brings a new copy of the fact after every change, so its sources are read again then.
  useEffect(() => {
    let gone = false;
    hub.fact(fact.id).then(
      (out) => {
        if (gone) return;
        setDetail(out.fact);
        setReasons(out.reasons);
      },
      () => {},
    );
    return () => {
      gone = true;
    };
  }, [hub, fact]);

  const run = async (work: () => Promise<unknown>, done: string, undo?: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await work();
      setMode("view");
      onChanged();
      toast(done, "ok", undo && { label: W.undo, run: () => void undo().then(onChanged, (e) => toast(errorText(e), "fail")) });
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };

  const forgotten = fact.stage === "let_go";
  const others = detail ? [...(detail.replacement ? [{ ...detail.replacement, label: W.replaced_by }] : []), ...detail.replaces.map((f) => ({ ...f, label: W.replaces }))] : [];

  return (
    <aside className="nod-card memory-detail">
      <div className="memory-detail-head">
        <button type="button" className="ghost memory-back" onClick={onBack} aria-label={W.close} title={W.close}>
          <Icon name="close" />
        </button>
        <span className="mini-tag">{fact.about}</span>
        <span className="muted-text" title={fullDate(fact.ts)}>
          {ago(fact.ts, Date.now() / 1000)}
        </span>
      </div>

      {mode === "edit" ? (
        <form
          className="memory-edit"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) run(() => hub.editFact(fact.id, text, tagsIn(tags)), W.toast_saved);
          }}
          onKeyDown={(e) => e.key === "Escape" && setMode("view")}
        >
          <textarea className="input" rows={5} value={text} aria-label={W.text_label} onChange={(e) => setText(e.target.value)} autoFocus />
          <input className="input" type="text" value={tags} aria-label={W.tags_label} placeholder={W.tags_label} onChange={(e) => setTags(e.target.value)} />
          <div className="buttons">
            <button type="submit" className="button primary" disabled={busy || !text.trim()}>
              {busy ? W.saving : W.save}
            </button>
            <button type="button" className="button" disabled={busy} onClick={() => setMode("view")}>
              {W.cancel}
            </button>
          </div>
        </form>
      ) : (
        <>
          <p className="memory-detail-text">{fact.text}</p>
          {fact.tags.length ? (
            <div className="chips">
              {fact.tags.map((t) => (
                <span key={t} className="mini-tag">
                  {t}
                </span>
              ))}
            </div>
          ) : null}
          {mode === "forget" ? (
            <div className="memory-why" role="group" aria-label={W.forget_why}>
              <strong>{W.forget_why}</strong>
              <div className="buttons">
                {reasons.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    className="button"
                    disabled={busy}
                    onClick={() => run(() => hub.changeFact(fact.id, "forget", r.id), W.toast_forgotten, () => hub.changeFact(fact.id, "restore"))}
                  >
                    {r.label}
                  </button>
                ))}
                <button type="button" className="button ghost" disabled={busy} onClick={() => setMode("view")}>
                  {W.cancel}
                </button>
              </div>
            </div>
          ) : (
            <div className="buttons">
              {forgotten ? (
                <button type="button" className="button primary" disabled={busy} onClick={() => run(() => hub.changeFact(fact.id, "restore"), W.toast_restored)}>
                  {W.restore}
                </button>
              ) : (
                <>
                  {fact.stage === "confirmed" ? null : (
                    <button type="button" className="button primary" disabled={busy} onClick={() => run(() => hub.changeFact(fact.id, "confirm"), W.toast_confirmed)}>
                      {W.confirm}
                    </button>
                  )}
                  <button
                    type="button"
                    className="button"
                    disabled={busy}
                    onClick={() => {
                      setText(fact.text);
                      setTags(fact.tags.join(", "));
                      setMode("edit");
                    }}
                  >
                    {W.edit}
                  </button>
                  <button type="button" className="button" disabled={busy || !reasons.length} onClick={() => setMode("forget")}>
                    {W.forget}
                  </button>
                </>
              )}
            </div>
          )}
        </>
      )}

      {others.map((f) => (
        <button key={f.id} type="button" className="memory-link" onClick={() => onOpen(f.id)}>
          <span className="muted-text">{f.label}</span>
          {f.text}
        </button>
      ))}

      {detail?.sources.length ? (
        <section className="memory-sources">
          <h3>{W.sources}</h3>
          {detail.sources.map((s) => {
            const body = (
              <>
                <span className="muted-text" title={fullDate(s.ts)}>
                  {[s.who, s.channel_label, day(s.ts)].filter(Boolean).join(", ")}
                </span>
                <span className="memory-quote">{excerpt(s.text, [], 600)}</span>
              </>
            );
            return s.section ? (
              <a key={s.id} className="memory-link" href={routeHash({ view: "section", id: s.section, at: s.id })} title={W.open_source}>
                {body}
              </a>
            ) : (
              <div key={s.id} className="memory-link">
                {body}
              </div>
            );
          })}
        </section>
      ) : null}
    </aside>
  );
}
