import type { Schedule, ScheduleRun } from "@diablo/hub";
import { useEffect, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { RunRow } from "./Runs";
import { ScheduleCard } from "./ScheduleCard";
import { ScheduleForm, sentence } from "./ScheduleForm";
import { useSchedules } from "./useSchedules";
import { draftOf, draftOfIdea, emptyDraft, repeatsWords, wallNow, type Draft } from "./when";
import { WORDS } from "./words";

const P = WORDS.page;
type Tab = "upcoming" | "paused" | "history";
const PAGE = 50;

/** Everything set to happen later: what comes, what is paused, and what became of it. */
export function Schedules() {
  const { list, error, reload } = useSchedules();
  const [tab, setTab] = useState<Tab>("upcoming");
  const [form, setForm] = useState<{ row?: Schedule; start: Draft } | null>(null);

  const zone = list?.timezone ?? "UTC";
  const writable = list?.writable ?? false;
  const paused = list?.schedules.filter((s) => s.status === "paused") ?? [];
  const upcoming = list?.schedules.filter((s) => s.status !== "paused") ?? [];
  const shown = tab === "paused" ? paused : upcoming;
  const trouble = error || (list && !list.writable ? list.error || P.standby : "");

  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{P.title}</h1>
        <button type="button" className="button primary" disabled={!writable} onClick={() => setForm({ start: emptyDraft(wallNow(zone)) })}>
          <Icon name="add" size={15} /> {P.new}
        </button>
      </div>

      <div className="filter-toolbar">
        <div className="pill-tabs" role="tablist">
          {([["upcoming", P.tab_upcoming, upcoming.length], ["paused", P.tab_paused, paused.length], ["history", P.tab_history, 0]] as const).map(([id, words, count]) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} className={`pill-tab ${tab === id ? "on" : ""}`} onClick={() => setTab(id)}>
              {words}
              {count ? <span className="pill-count">{count}</span> : null}
            </button>
          ))}
        </div>
      </div>

      {trouble ? (
        <div className="plan-trouble" role="alert">
          {sentence(trouble)}
        </div>
      ) : null}

      {!list ? (
        error ? null : <div className="empty-card">{P.loading}</div>
      ) : tab === "history" ? (
        <History latest={list.runs} zone={zone} />
      ) : (
        <>
          {shown.length ? (
            <div className="stack-list">
              {shown.map((row) => (
                <ScheduleCard key={row.id} row={row} zone={zone} writable={writable} onChanged={reload} onEdit={() => setForm({ row, start: draftOf(row, wallNow(zone)) })} />
              ))}
            </div>
          ) : (
            <div className="empty-card">
              <Icon name="calendar" size={24} />
              <strong>{tab === "paused" ? P.empty_paused : P.empty_upcoming}</strong>
            </div>
          )}
          {tab === "upcoming" && list.ideas.length && writable ? (
            <section className="plan-ideas">
              <h2>{P.ideas}</h2>
              <div>
                {list.ideas.map((idea) => (
                  <article key={idea.id} className="plan-idea">
                    <h3>{idea.title}</h3>
                    <span className="mini-tag">{`${repeatsWords({ recurrence: idea.repeat, repeats: WORDS.repeats[idea.repeat as keyof typeof WORDS.repeats] ?? idea.repeat })}, ${idea.due.split("T").pop()}`}</span>
                    <p>{idea.text}</p>
                    <button type="button" className="button small" onClick={() => setForm({ start: draftOfIdea(idea, wallNow(zone)) })}>
                      <Icon name="add" size={13} /> {WORDS.actions.add_idea}
                    </button>
                  </article>
                ))}
              </div>
            </section>
          ) : null}
        </>
      )}

      {form ? <ScheduleForm row={form.row} start={form.start} zone={zone} onClose={() => setForm(null)} onSaved={() => void reload()} /> : null}
    </div>
  );
}

/** The latest runs come with the list and stay fresh; the older ones are read a page at a time. */
function History({ latest, zone }: { latest: ScheduleRun[]; zone: string }) {
  const { hub } = useHub();
  const toast = useToast();
  const [older, setOlder] = useState<ScheduleRun[]>([]);
  const [more, setMore] = useState(latest.length >= PAGE);
  const [busy, setBusy] = useState(false);
  useEffect(() => setOlder((had) => [...latest, ...had].filter((run, i, all) => all.findIndex((x) => x.id === run.id) === i)), [latest]);

  const ids = new Set(latest.map((run) => run.id));
  const rows = [...latest, ...older.filter((run) => !ids.has(run.id))].sort((a, b) => b.due - a.due);

  const load = async () => {
    const last = rows[rows.length - 1];
    if (!last || busy) return;
    setBusy(true);
    try {
      // Two can be due at the very same time, so the last one's own time is asked for again; what is held already goes.
      const found = await hub.scheduleRuns({ before: last.due + 0.001, limit: PAGE });
      setOlder((had) => [...had, ...found.filter((run) => !had.some((each) => each.id === run.id))]);
      setMore(found.length === PAGE);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };

  if (!rows.length)
    return (
      <div className="empty-card">
        <Icon name="clock" size={24} />
        <strong>{P.empty_history}</strong>
      </div>
    );
  return (
    <>
      <ul className="plan-runs plan-history">
        {rows.map((run) => (
          <RunRow key={run.id} run={run} zone={zone} titled />
        ))}
      </ul>
      {more ? (
        <button type="button" className="button plan-more" disabled={busy} onClick={() => void load()}>
          {P.more}
        </button>
      ) : null}
    </>
  );
}
