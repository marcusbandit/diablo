import type { Task, TaskAsk, TaskState } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useState } from "react";
import { askOptions, MAIN_SECTION, questionHeader, questionText, taskAnswerText } from "../lib/asks";
import { ago } from "../lib/format";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { newClientId } from "../lib/messages";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";
import { AskChoices } from "./AskChoices";

const SOURCE = "web";

type Filter = "active" | "waiting" | "done" | "all";

const STATE_LABEL: Record<TaskState, string> = {
  queued: "Queued",
  working: "Working",
  waiting: "Waiting",
  done: "Done",
  failed: "Failed",
};

const STATE_TONE: Record<TaskState, string> = {
  queued: "muted",
  working: "info",
  waiting: "warn",
  done: "good",
  failed: "fail",
};

export function Tasks({ onActiveCount }: { onActiveCount?: (count: number) => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [filter, setFilter] = useState<Filter>("active");
  const [query, setQuery] = useState("");
  const [answering, setAnswering] = useState<Record<string, boolean>>({});

  const load = useCallback(() => {
    hub.tasks().then(
      (list) => {
        setTasks(list);
        const active = list.filter((t) => t.state === "queued" || t.state === "working" || t.state === "waiting").length;
        onActiveCount?.(active);
      },
      (e) => {
        setTasks((prev) => prev ?? []);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, onActiveCount, toast]);

  useEffect(load, [load]);

  useHubEvents((e) => {
    if (e.kind === "task") load();
  });

  const counts = useMemo(() => {
    const all = tasks ?? [];
    return {
      active: all.filter((t) => t.state === "queued" || t.state === "working" || t.state === "waiting").length,
      waiting: all.filter((t) => t.state === "waiting").length,
      done: all.filter((t) => t.state === "done" || t.state === "failed").length,
      all: all.length,
    };
  }, [tasks]);

  const visible = useMemo(() => {
    const list = tasks ?? [];
    const q = query.trim().toLowerCase();
    return list.filter((t) => {
      if (filter === "active" && !(t.state === "queued" || t.state === "working" || t.state === "waiting")) return false;
      if (filter === "waiting" && t.state !== "waiting") return false;
      if (filter === "done" && !(t.state === "done" || t.state === "failed")) return false;
      if (!q) return true;
      return (
        t.title.toLowerCase().includes(q) ||
        (t.step || "").toLowerCase().includes(q) ||
        (t.machine || "").toLowerCase().includes(q) ||
        (t.result || "").toLowerCase().includes(q)
      );
    });
  }, [tasks, filter, query]);

  const markSeen = async (id: string) => {
    try {
      await hub.taskSeen(id);
      setTasks((list) => (list ? list.map((t) => (t.id === id ? { ...t, seen_at: Date.now() / 1000 } : t)) : list));
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  // A T3 thread's question has no answer route on the hub: Diablo reads it in T3 and waits for
  // his word in chat, so the answer goes to the main section as a line of chat.
  const answer = async (t: Task, ask: TaskAsk, choices: number[], words: string): Promise<boolean> => {
    setAnswering((a) => ({ ...a, [t.id]: true }));
    try {
      await hub.chat(MAIN_SECTION, taskAnswerText(t, ask, choices, words), newClientId(), SOURCE);
      toast("Answer sent to Diablo");
      return true;
    } catch (e) {
      toast(errorText(e), "fail");
      return false;
    } finally {
      setAnswering((a) => ({ ...a, [t.id]: false }));
    }
  };

  return (
    <div className="page nod-page">
      <header className="pagehead">
        <h1>Tasks</h1>
        <button type="button" className="button" onClick={load}>
          <Icon name="retry" size={14} /> Refresh
        </button>
      </header>

      <div className="filter-toolbar">
        <div className="pill-tabs" role="tablist">
          {(
            [
              ["active", "Active", counts.active],
              ["waiting", "Needs you", counts.waiting],
              ["done", "Finished", counts.done],
              ["all", "All", counts.all],
            ] as const
          ).map(([key, label, count]) => (
            <button
              key={key}
              type="button"
              className={`pill-tab ${filter === key ? "on" : ""}`}
              aria-pressed={filter === key}
              onClick={() => setFilter(key)}
            >
              <span>{label}</span>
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
            placeholder="Filter tasks"
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      {tasks === null ? (
        <div className="empty-card">Loading tasks</div>
      ) : visible.length === 0 ? (
        <div className="empty-card">
          <Icon name="tasks" size={24} />
          <strong>{filter === "active" && !query.trim() ? "Nothing running" : "No matching tasks"}</strong>
        </div>
      ) : (
        <div className="stack-list">
          {visible.map((t) => {
            const ts = t.updated_at || t.finished_at || t.started_at || 0;
            const unseen = !t.seen_at && (t.state === "done" || t.state === "failed" || t.state === "waiting");
            return (
              <article key={t.id} className={`nod-card task-card ${unseen ? "unseen" : ""}`}>
                <div className="nod-card-head">
                  <div className="nod-card-title-row">
                    <span className={`status-pill ${STATE_TONE[t.state]}`}>{STATE_LABEL[t.state]}</span>
                    <h2>{t.title}</h2>
                  </div>
                  <div className="nod-card-meta">
                    {t.machine ? <span className="mini-tag">{t.machine}</span> : null}
                    <span className="mini-tag">{t.kind === "self_improvement" ? "Self" : "Partner"}</span>
                    {ts ? <span>{ago(ts, Date.now() / 1000)}</span> : null}
                  </div>
                </div>
                {t.step ? <p className="task-step">{t.step}</p> : null}
                {t.state === "waiting" && t.ask ? (
                  <div className="task-ask">
                    <div className="task-ask-head">
                      <b>{questionHeader(t.ask, t.ask.kind === "approval" ? "Approval" : "Question")}</b>
                      {t.ask.multi ? <span className="mini-tag">Pick any</span> : null}
                      {t.ask.more ? <span className="mini-tag">{t.ask.more} more after this</span> : null}
                    </div>
                    <p className="approval-body">{questionText(t.ask)}</p>
                    <AskChoices
                      options={askOptions(t.ask)}
                      multi={t.ask.multi === true}
                      allowText
                      busy={Boolean(answering[t.id])}
                      onAnswer={(choices, words) => answer(t, t.ask!, choices, words)}
                    />
                  </div>
                ) : null}
                {t.result ? <p className="task-result">{t.result}</p> : null}
                <div className="task-foot">
                  <div className="task-links">
                    {t.links?.pr ? (
                      <a className="button small" href={t.links.pr} target="_blank" rel="noreferrer">
                        <Icon name="open" size={13} />
                        {t.links.pr_number ? `PR #${t.links.pr_number}` : "Pull request"}
                        {t.links.pr_state ? ` (${t.links.pr_state})` : ""}
                      </a>
                    ) : null}
                    {t.links?.issue ? (
                      <a className="button small" href={t.links.issue} target="_blank" rel="noreferrer">
                        <Icon name="open" size={13} /> Issue
                      </a>
                    ) : null}
                    {t.links?.thread ? (
                      <a className="button small" href={t.links.thread} target="_blank" rel="noreferrer">
                        <Icon name="open" size={13} /> Thread
                      </a>
                    ) : null}
                  </div>
                  {unseen ? (
                    <button type="button" className="ghost small" onClick={() => markSeen(t.id)}>
                      <Icon name="done" size={14} /> Mark seen
                    </button>
                  ) : null}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
