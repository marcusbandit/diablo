import type { Order, Schedule, ScheduleRun } from "@diablo/hub";
import { useEffect, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Hooks } from "./Hooks";
import { emptyOrder, orderDraft, type OrderDraft } from "./order";
import { OrderCard } from "./OrderCard";
import { OrderForm } from "./OrderForm";
import { RunRow } from "./Runs";
import { ScheduleCard } from "./ScheduleCard";
import { Kinds, ScheduleForm, sentence } from "./ScheduleForm";
import { useSchedules } from "./useSchedules";
import { draftOf, draftOfIdea, emptyDraft, repeatsWords, wallNow, type Draft } from "./when";
import { WORDS } from "./words";

const P = WORDS.page;
type Tab = "upcoming" | "orders" | "paused" | "history";
const PAGE = 50;

/** Everything that runs without him: what comes, what starts when something happens, what is paused, and what became of it. */
export function Schedules() {
  const { list, orders, hooks, error, reload } = useSchedules();
  const [tab, setTab] = useState<Tab>("upcoming");
  const [form, setForm] = useState<{ row?: Schedule; start: Draft } | null>(null);
  const [order, setOrder] = useState<{ row?: Order; start: OrderDraft } | null>(null);

  const zone = list?.timezone ?? "UTC";
  const writable = list?.writable ?? false;
  const paused = list?.schedules.filter((s) => s.status === "paused") ?? [];
  const upcoming = list?.schedules.filter((s) => s.status !== "paused") ?? [];
  const shown = tab === "paused" ? paused : tab === "upcoming" ? upcoming : [];
  const resting = orders?.orders.filter((o) => o.status === "paused") ?? [];
  const standing = orders?.orders.filter((o) => o.status !== "paused") ?? [];
  const stood = tab === "paused" ? resting : tab === "orders" ? standing : [];
  const newOrder = orders?.triggers.length ? () => (setForm(null), setOrder({ start: emptyOrder(orders.triggers[0]!.kind) })) : undefined;
  const newSchedule = (kind: Draft["kind"] = "task") => (setOrder(null), setForm({ start: { ...emptyDraft(wallNow(zone)), kind, ...(kind === "message" ? { cadence: "none" as const } : {}) } }));
  const trouble = error || (list && !list.writable ? list.error || P.standby : "");

  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{P.title}</h1>
        <button type="button" className="button primary" disabled={!writable} onClick={() => (tab === "orders" && newOrder ? newOrder() : newSchedule())}>
          <Icon name="add" size={15} /> {P.new}
        </button>
      </div>

      <div className="filter-toolbar">
        <div className="pill-tabs" role="tablist">
          {([["upcoming", P.tab_upcoming, upcoming.length], ...(orders ? [["orders", P.tab_orders, standing.length] as const] : []), ["paused", P.tab_paused, paused.length + resting.length], ["history", P.tab_history, 0]] as const).map(([id, words, count]) => (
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
          {shown.length || stood.length ? (
            <div className="stack-list">
              {stood.map((row) => (
                <OrderCard key={`order-${row.id}`} row={row} zone={zone} writable={orders?.writable ?? false} onChanged={reload} onEdit={() => setOrder({ row, start: orderDraft(row) })} />
              ))}
              {shown.map((row) => (
                <ScheduleCard key={row.id} row={row} zone={zone} writable={writable} onChanged={reload} onEdit={() => setForm({ row, start: draftOf(row, wallNow(zone)) })} />
              ))}
            </div>
          ) : (
            <div className="empty-card">
              <Icon name={tab === "orders" ? "bolt" : "calendar"} size={24} />
              <strong>{tab === "paused" ? P.empty_paused : tab === "orders" ? P.empty_orders : P.empty_upcoming}</strong>
            </div>
          )}
          {tab === "orders" && orders?.triggers.some((each) => each.kind === "web.hook") ? <Hooks hooks={hooks} writable={orders.writable} zone={zone} onChanged={reload} /> : null}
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

      {form ? <ScheduleForm row={form.row} start={form.start} zone={zone} onOrder={newOrder} onClose={() => setForm(null)} onSaved={() => void reload()} /> : null}
      {order && orders ? (
        <OrderForm
          row={order.row}
          start={order.start}
          list={orders}
          kinds={order.row ? null : <Kinds kind="order" onPick={newSchedule} onOrder={() => {}} />}
          onClose={() => setOrder(null)}
          onSaved={() => void reload()}
        />
      ) : null}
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
