import type { MemoryFact, MemoryPage } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ago } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { FactCard } from "./Fact";
import { countOf, factsOf, tagsIn, tagsOf, type Tab } from "./facts";

const W = WORDS.memory;
const TABS: { id: Tab; name: string }[] = [
  { id: "all", name: W.all },
  { id: "mentioned", name: W.mentioned },
  { id: "learned", name: W.learned },
  { id: "confirmed", name: W.confirmed },
  { id: "let_go", name: W.let_go },
];

export function Memory() {
  const { hub } = useHub();
  const toast = useToast();
  const [page, setPage] = useState<MemoryPage | null>(null);
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState<Tab>("all");
  const [tag, setTag] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  /** The fact he is changing. It stays open whatever the list does. */
  const [held, setHeld] = useState<MemoryFact | null>(null);
  /** One he followed a link to, which the list may not hold. */
  const [linked, setLinked] = useState<MemoryFact | null>(null);
  const [adding, setAdding] = useState(false);
  const [newText, setNewText] = useState("");
  const [newTags, setNewTags] = useState("");
  const [saving, setSaving] = useState(false);

  // The hub searches every fact (text and tags); the browser only narrows its answer.
  const asked = useRef(0);
  const load = useCallback(
    (q = "") => {
      const ticket = ++asked.current;
      hub.memory(q).then(
        (found) => ticket === asked.current && setPage(found),
        (e) => {
          if (ticket !== asked.current) return;
          setPage((prev) => prev ?? { q, total: 0, groups: [], reasons: [] });
          toast(errorText(e), "fail");
        },
      );
    },
    [hub, toast],
  );

  const term = query.trim();
  const now = useRef(term);
  now.current = term;
  const reload = useCallback(() => load(now.current), [load]);
  useEffect(() => {
    const timer = setTimeout(() => load(term), term ? 250 : 0);
    return () => clearTimeout(timer);
  }, [load, term]);

  useHubEvents((e) => {
    // What he tells the hub to keep, and what Diablo picks up on his own.
    if (e.kind === "memory" || (e.kind === "learned" && e.what === "fact")) reload();
  });

  const tags = useMemo(() => (page ? tagsOf(page) : []), [page]);
  const wanted = tags.includes(tag) ? tag : "";
  const visible = useMemo(() => (page ? factsOf(page, tab, wanted) : []), [page, tab, wanted]);
  const inPage = (id: number) => page?.groups.flatMap((g) => g.facts).find((f) => f.id === id);
  // With nothing picked the first one shows, and stays when a newer one takes its place in the list.
  const resting = useRef<number | null>(null);
  const selected =
    (held && (inPage(held.id) ?? held)) ??
    visible.find((f) => f.id === selectedId) ??
    (linked?.id === selectedId ? linked : null) ??
    visible.find((f) => f.id === resting.current) ??
    visible[0] ??
    null;
  resting.current = selected?.id ?? null;

  const pick = (id: number | null) => {
    setHeld(null);
    setLinked(null);
    setSelectedId(id);
  };

  const open = async (id: number) => {
    let fact = inPage(id);
    if (!fact) {
      try {
        fact = (await hub.fact(id)).fact;
      } catch (e) {
        toast(errorText(e), "fail");
        return;
      }
      setQuery("");
    }
    setTag("");
    setTab(fact.stage);
    pick(id);
    setLinked(fact);
  };

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = newText.trim();
    if (!text) return;
    setSaving(true);
    try {
      const out = await hub.addFact(text, tagsIn(newTags));
      setNewText("");
      setNewTags("");
      setAdding(false);
      toast("Memory saved");
      reload();
      pick(out.id);
    } catch (err) {
      toast(errorText(err), "fail");
    } finally {
      setSaving(false);
    }
  };

  const exportMarkdown = async () => {
    let out: { markdown: string; filename: string };
    try {
      out = await hub.exportMemory();
    } catch (err) {
      toast(errorText(err), "fail");
      return;
    }
    const blob = new Blob([out.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = out.filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="page nod-page">
      <header className="pagehead">
        <h1>Memory</h1>
        <div className="buttons">
          <button type="button" className="button" onClick={exportMarkdown} disabled={!page?.total}>
            <Icon name="download" size={14} /> Export
          </button>
          <button type="button" className="button primary" onClick={() => setAdding((v) => !v)}>
            <Icon name="add" size={14} /> {adding ? "Close" : "Add note"}
          </button>
        </div>
      </header>

      {adding ? (
        <form className="nod-card memory-add" onSubmit={add}>
          <textarea
            className="input"
            rows={3}
            value={newText}
            placeholder="Write a lasting fact Diablo should remember"
            onChange={(e) => setNewText(e.target.value)}
            autoFocus
          />
          <div className="memory-add-row">
            <input
              className="input"
              type="text"
              value={newTags}
              placeholder="Tags (comma separated, optional)"
              onChange={(e) => setNewTags(e.target.value)}
            />
            <button type="submit" className="button primary" disabled={saving || !newText.trim()}>
              {saving ? "Saving" : "Save note"}
            </button>
          </div>
        </form>
      ) : null}

      <div className="filter-toolbar">
        <div className="pill-tabs">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              className={`pill-tab ${tab === t.id ? "on" : ""}`}
              aria-pressed={tab === t.id}
              onClick={() => {
                setLinked(null);
                setTab(t.id);
              }}
            >
              <span>{t.name}</span>
              <span className="pill-count">{page ? countOf(page, t.id) : 0}</span>
            </button>
          ))}
        </div>
        {tags.length ? (
          <select className="input memory-tag" value={wanted} aria-label={W.any_tag} onChange={(e) => setTag(e.target.value)}>
            <option value="">{W.any_tag}</option>
            {tags.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        ) : null}
        <div className="search-box">
          <Icon name="search" size={15} />
          <input
            className="input"
            type="search"
            value={query}
            placeholder="Search memory"
            onChange={(e) => {
              setLinked(null);
              setQuery(e.target.value);
            }}
          />
        </div>
      </div>

      {page === null ? (
        <div className="empty-card">Loading memory</div>
      ) : !selected ? (
        <div className="empty-card">
          <Icon name="memory" size={24} />
          <strong>{term || wanted || tab !== "all" ? "No memories match" : "No memories yet"}</strong>
        </div>
      ) : (
        <div className={`memory-grid ${selected.id === selectedId ? "picked" : ""}`}>
          <div className="memory-list">
            {visible.map((f) => {
              const on = selected.id === f.id;
              return (
                <button
                  key={f.id}
                  type="button"
                  className={`memory-row ${on ? "on" : ""}`}
                  aria-current={on ? "true" : undefined}
                  onClick={() => pick(f.id)}
                >
                  <span className="memory-row-text">{f.text}</span>
                  <span className="memory-row-meta">{ago(f.ts, Date.now() / 1000)}</span>
                </button>
              );
            })}
          </div>
          <FactCard key={selected.id} fact={selected} reasons={page.reasons} onHold={setHeld} onChanged={reload} onOpen={open} onBack={() => pick(null)} />
        </div>
      )}
    </div>
  );
}
