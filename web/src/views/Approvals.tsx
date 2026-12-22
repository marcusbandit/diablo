import type { Pending } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { answerable, askOptions, questionHeader, questionText } from "../lib/asks";
import { ago } from "../lib/format";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { newClientId } from "../lib/messages";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";
import { ApprovalDetail } from "../ui/ApprovalDetail";
import { AskChoices } from "./AskChoices";
import { ApprovalTabs } from "./Standing";
import { OpenPage } from "./browser/OpenPage";

const SOURCE = "web";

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

  const load = useCallback(() => {
    hub.questions().then(
      (all) => {
        const list = all.filter(answerable);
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

  // The hub records the pick and then runs Diablo's reply before it answers, so this waits for
  // the whole turn. The question event that lands first takes the card off the list.
  const pick = async (q: Pending, choices: number[], text: string): Promise<boolean> => {
    setBusy((b) => ({ ...b, [q.id]: true }));
    try {
      await hub.answerAndWait(q.id, { choices, ...(text ? { text } : {}) }, newClientId(), SOURCE);
      toast("Answered");
      load();
      return true;
    } catch (e) {
      toast(errorText(e), "fail");
      return false;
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
        <h1>Approvals and asks</h1>
        <button type="button" className="button" onClick={load}>
          <Icon name="retry" size={14} /> Refresh
        </button>
      </header>
      <ApprovalTabs always={false} />

      {items === null ? (
        <div className="empty-card">Loading pending asks</div>
      ) : items.length === 0 ? (
        <div className="empty-card">
          <Icon name="done" size={24} />
          <strong>Nothing waiting on you</strong>
        </div>
      ) : (
        <div className="stack-list">
          {items.map((q) => {
            const created = typeof q.created === "number" ? q.created : 0;
            const body = questionText(q);
            return (
              <article key={q.id} className="nod-card approval-card">
                <div className="nod-card-head">
                  <div className="nod-card-title-row">
                    <span className="status-pill warn">Waiting</span>
                    <h2>{questionHeader(q)}</h2>
                    {q.multi ? <span className="mini-tag">Pick any</span> : null}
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
                <ApprovalDetail approval={q.approval} />
                {q.page === "browser" ? <OpenPage conv={q.conv ?? ""} disabled={Boolean(busy[q.id])} onDone={() => void pick(q, [0], "")} /> : null}
                <AskChoices
                  options={askOptions(q)}
                  multi={q.multi === true}
                  allowText={q.allow_text !== false}
                  busy={Boolean(busy[q.id])}
                  onAnswer={(choices, text) => pick(q, choices, text)}
                  onDismiss={() => dismiss(q)}
                />
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
