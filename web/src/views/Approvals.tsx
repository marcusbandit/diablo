import type { Pending } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { ago, str } from "../lib/format";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";

type Option = { label: string; note?: string; recommended?: boolean };

function optionsOf(q: Pending): Option[] {
  if (!Array.isArray(q.options)) return [];
  const out: Option[] = [];
  for (const o of q.options) {
    if (typeof o === "string" && o) {
      out.push({ label: o });
    } else if (o && typeof o === "object") {
      const rec = o as Record<string, unknown>;
      const label = str(rec.label) || str(rec.text);
      if (label) {
        out.push({
          label,
          note: str(rec.note) || str(rec.description) || undefined,
          recommended: rec.recommended === true,
        });
      }
    }
  }
  return out;
}

export function Approvals({
  onCount,
  onOpenSection,
}: {
  onCount?: (count: number) => void;
  onOpenSection: (id: string) => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const [items, setItems] = useState<Pending[] | null>(null);
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});

  const load = useCallback(() => {
    hub.questions().then(
      (list) => {
        setItems(list);
        onCount?.(list.length);
      },
      (e) => {
        setItems((prev) => prev ?? []);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, onCount, toast]);

  useEffect(load, [load]);

  useHubEvents((e) => {
    if (e.kind === "question" || e.kind === "message") load();
  });

  const pick = async (q: Pending, index?: number, text?: string) => {
    setBusy((b) => ({ ...b, [q.id]: true }));
    try {
      await hub.answerQuestion(q.id, {
        ...(index != null ? { choices: [index] } : {}),
        ...(text?.trim() ? { text: text.trim() } : {}),
      });
      toast("Answer sent");
      setNotes((n) => ({ ...n, [q.id]: "" }));
      load();
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy((b) => ({ ...b, [q.id]: false }));
    }
  };

  const dismiss = async (q: Pending) => {
    setBusy((b) => ({ ...b, [q.id]: true }));
    try {
      await hub.cancelQuestion(q.id);
      toast("Dismissed");
      load();
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy((b) => ({ ...b, [q.id]: false }));
    }
  };

  return (
    <div className="page nod-page">
      <header className="pagehead">
        <div>
          <h1>Approvals and asks</h1>
          <p className="pagesub">Questions and actions waiting for your decision across every channel.</p>
        </div>
        <button type="button" className="button" onClick={load}>
          <Icon name="retry" size={14} /> Refresh
        </button>
      </header>

      {items === null ? (
        <div className="empty-card">Loading pending asks</div>
      ) : items.length === 0 ? (
        <div className="empty-card">
          <Icon name="done" size={24} />
          <strong>Nothing waiting on you</strong>
          <span>When Diablo needs confirmation or a choice, it appears here and inline in chat.</span>
        </div>
      ) : (
        <div className="stack-list">
          {items.map((q) => {
            const opts = optionsOf(q);
            const title = str(q.title) || str(q.header) || "Decision needed";
            const body = str(q.prompt) || str(q.text) || str(q.body);
            const created = typeof q.created === "number" ? q.created : typeof q.ts === "number" ? q.ts : 0;
            const working = Boolean(busy[q.id]);
            const note = notes[q.id] ?? "";
            const allowFree = q.allow_text !== false;
            return (
              <article key={q.id} className="nod-card approval-card">
                <div className="nod-card-head">
                  <div className="nod-card-title-row">
                    <span className="status-pill warn">Waiting</span>
                    <h2>{title}</h2>
                  </div>
                  <div className="nod-card-meta">
                    {created ? <span>{ago(created, Date.now() / 1000)}</span> : null}
                    {q.section ? (
                      <button type="button" className="ghost small" onClick={() => onOpenSection(q.section!)}>
                        Open {q.section}
                      </button>
                    ) : null}
                  </div>
                </div>
                {body ? <p className="approval-body">{body}</p> : null}
                {opts.length > 0 ? (
                  <div className="approval-options">
                    {opts.map((opt, idx) => (
                      <button
                        key={idx}
                        type="button"
                        className={`button ${opt.recommended || idx === 0 ? "primary" : ""}`}
                        disabled={working}
                        onClick={() => pick(q, idx)}
                      >
                        <span>{opt.label}</span>
                        {opt.recommended ? <span className="mini-tag">Recommended</span> : null}
                      </button>
                    ))}
                  </div>
                ) : null}
                {allowFree ? (
                  <form
                    className="approval-reply"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (note.trim()) pick(q, undefined, note);
                    }}
                  >
                    <input
                      className="input"
                      type="text"
                      value={note}
                      disabled={working}
                      placeholder="Or reply with your own note"
                      onChange={(e) => setNotes((n) => ({ ...n, [q.id]: e.target.value }))}
                    />
                    <button type="submit" className="button" disabled={working || !note.trim()}>
                      Send
                    </button>
                    <button type="button" className="ghost" disabled={working} onClick={() => dismiss(q)} title="Dismiss this ask">
                      Dismiss
                    </button>
                  </form>
                ) : (
                  <div className="approval-foot">
                    <button type="button" className="ghost small" disabled={working} onClick={() => dismiss(q)}>
                      Dismiss
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
