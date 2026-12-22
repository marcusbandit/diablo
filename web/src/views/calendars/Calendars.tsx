import type { AccountKind, Agenda as Planned, CalendarAccount } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { named } from "../connections/lists";
import { AccountCard } from "./AccountCard";
import { Agenda } from "./Agenda";
import { signedInSince, signs } from "./lists";
import { Walk } from "./Walk";
import { WORDS as W } from "./words";

/** His own calendars: what is planned, and the accounts it comes from. */
export function Calendars() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [list, setList] = useState<CalendarAccount[] | null>(null);
  const [agenda, setAgenda] = useState<Planned | null>(null);
  const [error, setError] = useState("");
  const [picking, setPicking] = useState(false);
  const [walk, setWalk] = useState<{ kind: AccountKind; account?: CalendarAccount } | null>(null);
  const before = useRef<CalendarAccount[]>([]);
  const asked = useRef(0);
  const [came, setCame] = useState("");
  const adding = useRef<HTMLButtonElement>(null);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const [accounts, planned] = await Promise.all([hub.calendars(), hub.agenda()]);
      if (mine !== asked.current) return;
      setList(accounts);
      setAgenda(planned);
      setError("");
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [hub]);
  /** One change. Its answer is the accounts, and what is planned is read anew. */
  const change = useCallback(
    async (work: () => Promise<CalendarAccount[]>) => {
      try {
        const found = await work();
        setList(found);
        return found;
      } finally {
        void reload();
      }
    },
    [reload],
  );
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "calendars" && typeof (e as { signed_in?: string }).signed_in === "string") setCame((e as { signed_in?: string }).signed_in!);
    if (e.kind === "calendars" || (e.kind === "panel" && (e as { modules?: string[] }).modules?.includes("calendar"))) void reload();
  });

  const open = (kind: AccountKind, account?: CalendarAccount) => {
    before.current = list ?? [];
    setCame("");
    setPicking(false);
    setWalk({ kind, account });
  };
  /** A sign in ends in another tab: the walk closes when the account is there. */
  useEffect(() => {
    if (!walk || !list || !signs(walk.kind)) return;
    const done = signedInSince(before.current, list, walk.kind, walk.account?.id, came);
    if (!done) return;
    setWalk(null);
    toast(named(W.added, done.name));
  }, [walk, list, came, toast]);

  const ideas = (
    <div className="cal-ideas">
      {W.ideas.map((idea) => (
        <article key={idea.kind} className="plan-idea">
          <h3>{idea.name}</h3>
          <p className="link-ask">{idea.ask}</p>
          <button type="button" className="button small" onClick={() => open(idea.kind as AccountKind)}>
            <Icon name="add" size={13} /> {W.connect}
          </button>
        </article>
      ))}
    </div>
  );

  return (
    <div className="page nod-page cal-page">
      <div className="pagehead">
        <h1>{W.title}</h1>
        {list?.length ? (
          <button ref={adding} type="button" className="button primary" onClick={() => setPicking(true)}>
            <Icon name="add" size={15} /> {W.new}
          </button>
        ) : null}
      </div>
      {error ? (
        <div className="plan-trouble" role="alert">
          {error}
        </div>
      ) : null}
      {!list ? (
        error ? null : <div className="empty-card">{W.loading}</div>
      ) : (
        <div className={list.length ? "cal-split" : "cal-start"}>
          {list.length ? null : ideas}
          {agenda && (list.length || agenda.entries.length) ? (
            <section className="cal-coming">
              <h2>{W.coming}</h2>
              <Agenda agenda={agenda} />
            </section>
          ) : null}
          {list.length ? (
            <div className="cal-accounts">
              {list.map((account) => (
                <AccountCard key={account.id} account={account} onChange={change} onGone={() => adding.current?.focus()} onSignIn={() => open(account.kind, account)} />
              ))}
            </div>
          ) : null}
        </div>
      )}
      {picking ? (
        <Modal label={W.new} className="plan-modal" onClose={() => setPicking(false)}>
          <div className="plan-form">
            <header>
              <h2>{W.new}</h2>
              <button type="button" className="ghost" onClick={() => setPicking(false)} aria-label={W.walk.close} title={W.walk.close}>
                <Icon name="close" size={16} />
              </button>
            </header>
            <div className="cal-walk">{ideas}</div>
          </div>
        </Modal>
      ) : null}
      {walk ? <Walk key={`${walk.kind}-${walk.account?.id ?? ""}`} kind={walk.kind} account={walk.account} agenda={agenda} before={before.current} onClose={() => setWalk(null)} onSave={change} /> : null}
    </div>
  );
}
