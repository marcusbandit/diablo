import type { Fact } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ago, fullDate } from "../lib/format";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";

export function Memory() {
  const { hub } = useHub();
  const toast = useToast();
  const [facts, setFacts] = useState<Fact[] | null>(null);
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState<string>("all");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [newText, setNewText] = useState("");
  const [newTags, setNewTags] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    hub.facts("", 300).then(
      (list) => setFacts(list),
      (e) => {
        setFacts((prev) => prev ?? []);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, toast]);

  useEffect(load, [load]);

  useHubEvents((e) => {
    if (e.kind === "learned" && e.what === "fact") load();
  });

  const tagCounts = useMemo(() => {
    const map = new Map<string, number>();
    for (const f of facts ?? []) {
      const list = f.tags?.length ? f.tags : ["general"];
      for (const t of list) map.set(t, (map.get(t) ?? 0) + 1);
    }
    return [...map.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10);
  }, [facts]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (facts ?? []).filter((f) => {
      const tags = f.tags?.length ? f.tags : ["general"];
      if (tag !== "all" && !tags.includes(tag)) return false;
      if (!q) return true;
      return f.text.toLowerCase().includes(q) || tags.some((t) => t.toLowerCase().includes(q));
    });
  }, [facts, query, tag]);

  const selected = useMemo(() => visible.find((f) => f.id === selectedId) ?? visible[0] ?? null, [visible, selectedId]);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = newText.trim();
    if (!text) return;
    setSaving(true);
    try {
      const tags = newTags
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const out = await hub.addFact(text, tags);
      setNewText("");
      setNewTags("");
      setAdding(false);
      toast("Memory saved");
      load();
      setSelectedId(out.id);
    } catch (err) {
      toast(errorText(err), "fail");
    } finally {
      setSaving(false);
    }
  };

  const exportMarkdown = () => {
    const rows = (facts ?? []).map((f) => {
      const tags = f.tags?.length ? ` [${f.tags.join(", ")}]` : "";
      return `- ${f.text}${tags}`;
    });
    const blob = new Blob([`# Diablo memory\n\n${rows.join("\n")}\n`], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "diablo-memory.md";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="page nod-page">
      <header className="pagehead">
        <div>
          <h1>Memory</h1>
          <p className="pagesub">Facts Diablo keeps across conversations, voice turns, and devices.</p>
        </div>
        <div className="buttons">
          <button type="button" className="button" onClick={exportMarkdown} disabled={!facts?.length}>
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
          <button type="button" className={`pill-tab ${tag === "all" ? "on" : ""}`} onClick={() => setTag("all")}>
            <span>All</span>
            <span className="pill-count">{facts?.length ?? 0}</span>
          </button>
          {tagCounts.map(([name, count]) => (
            <button key={name} type="button" className={`pill-tab ${tag === name ? "on" : ""}`} onClick={() => setTag(name)}>
              <span>{name}</span>
              <span className="pill-count">{count}</span>
            </button>
          ))}
        </div>
        <div className="search-box">
          <Icon name="search" size={15} />
          <input
            className="input"
            type="search"
            value={query}
            placeholder="Search memory"
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      {facts === null ? (
        <div className="empty-card">Loading memory</div>
      ) : visible.length === 0 ? (
        <div className="empty-card">
          <Icon name="memory" size={24} />
          <strong>No memories match</strong>
          <span>Add a note above or clear your search filter.</span>
        </div>
      ) : (
        <div className="memory-grid">
          <div className="memory-list">
            {visible.map((f) => {
              const on = selected?.id === f.id;
              return (
                <button
                  key={f.id}
                  type="button"
                  className={`memory-row ${on ? "on" : ""}`}
                  aria-current={on ? "true" : undefined}
                  onClick={() => setSelectedId(f.id)}
                >
                  <span className="memory-row-text">{f.text}</span>
                  <span className="memory-row-meta">{ago(f.ts, Date.now() / 1000)}</span>
                </button>
              );
            })}
          </div>
          {selected ? (
            <aside className="nod-card memory-detail">
              <div className="memory-detail-head">
                <span className="mono">#{selected.id}</span>
                <span className="muted-text" title={fullDate(selected.ts)}>
                  Saved {ago(selected.ts, Date.now() / 1000)}
                </span>
              </div>
              <p className="memory-detail-text">{selected.text}</p>
              <div className="chips">
                {(selected.tags?.length ? selected.tags : ["general"]).map((t) => (
                  <span key={t} className="mini-tag">
                    {t}
                  </span>
                ))}
              </div>
            </aside>
          ) : null}
        </div>
      )}
    </div>
  );
}
