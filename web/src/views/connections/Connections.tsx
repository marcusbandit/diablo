import type { Connection } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { Icon } from "../../ui/Icon";
import { ConnectionCard } from "./ConnectionCard";
import { ConnectionForm } from "./ConnectionForm";
import { WORDS as W } from "./words";

/** The services he may use, and how he may use each of their tools. */
export function Connections() {
  const { hub, link } = useHub();
  const [list, setList] = useState<Connection[] | null>(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState<{ key: number; connection?: Connection; name: string } | null>(null);
  const asked = useRef(0);
  const opening = useRef(0);
  const adding = useRef<HTMLButtonElement>(null);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const found = await hub.connections();
      if (mine !== asked.current) return;
      setList(found);
      setError("");
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [hub]);
  /** One change. Its answer is the list, unless a later look at it is already under way. One that fails looks again. */
  const change = useCallback(
    async (work: () => Promise<Connection[]>) => {
      const mine = ++asked.current;
      let found: Connection[];
      try {
        found = await work();
      } catch (e) {
        void reload();
        throw e;
      }
      if (mine === asked.current) setList(found);
      else void reload();
      return found;
    },
    [reload],
  );
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "connections" || e.kind === "question") void reload();
  });

  const open = (next: { connection?: Connection; name: string }) => setForm({ ...next, key: ++opening.current });

  return (
    <div className="page nod-page">
      <div className="pagehead">
        <h1>{W.title}</h1>
        <button ref={adding} type="button" className="button primary" disabled={!list} onClick={() => open({ name: "" })}>
          <Icon name="add" size={15} /> {W.new}
        </button>
      </div>

      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : null}

      {!list ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : list.length ? (
        <div className="stack-list">
          {list.map((connection) => (
            <ConnectionCard
              key={connection.id}
              connection={connection}
              onChange={change}
              onGone={() => adding.current?.focus()}
              onEdit={() => open({ connection, name: connection.name })}
            />
          ))}
        </div>
      ) : (
        <>
          <div className="empty-card">
            <Icon name="connections" size={24} />
            <strong>{W.empty}</strong>
          </div>
          <section className="plan-ideas">
            <div>
              {W.ideas.map((idea) => (
                <article key={idea.name} className="plan-idea">
                  <h3>{idea.name}</h3>
                  <p className="link-ask">{idea.ask}</p>
                  <button type="button" className="button small" onClick={() => open({ name: idea.name })}>
                    <Icon name="add" size={13} /> {W.add_idea}
                  </button>
                </article>
              ))}
            </div>
          </section>
        </>
      )}

      {form ? <ConnectionForm key={form.key} connection={form.connection} name={form.name} onClose={() => setForm(null)} onSave={change} /> : null}
    </div>
  );
}
