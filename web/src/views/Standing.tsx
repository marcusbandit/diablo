import type { StandingRule } from "@diablo/hub";
import { useCallback, useEffect, useState } from "react";
import { ago } from "../lib/format";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { routeHash } from "../lib/route";
import { useToast } from "../lib/toast";
import { fill, WORDS } from "../lib/words";
import { Icon } from "../ui/Icon";

const W = WORDS.standing;

const TABS = [
  { id: "waiting", words: W.tab_waiting, to: routeHash({ view: "approvals" }) },
  { id: "always", words: W.tab_always, to: routeHash({ view: "approvals", always: true }) },
  { id: "tools", words: W.tab_tools, to: routeHash({ view: "approvals", tools: true }) },
] as const;

export function ApprovalTabs({ on }: { on: (typeof TABS)[number]["id"] }) {
  return (
    <nav className="pill-tabs approval-tabs">
      {TABS.map((tab) => (
        <a key={tab.id} className={`pill-tab ${tab.id === on ? "on" : ""}`} href={tab.to} aria-current={tab.id === on ? "page" : undefined}>
          {tab.words}
        </a>
      ))}
    </nav>
  );
}

/** What he said always yes to, each with a way to end it. */
export function Standing() {
  const { hub } = useHub();
  const toast = useToast();
  const [rules, setRules] = useState<StandingRule[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [asked, setAsked] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    hub.standingRules().then(
      (found) => {
        setRules(found);
        setFailed(false);
      },
      (e) => {
        setFailed(true);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, toast]);
  useEffect(load, [load]);
  useHubEvents((e) => {
    // A rule changed from mail tells only the mail panel.
    const fromMail = e.kind === "panel" && Array.isArray(e.modules) && e.modules.includes("mail");
    if (e.kind === "approval_rules" || e.kind === "question" || fromMail) load();
  });

  const stop = async (rule: StandingRule) => {
    setBusy(true);
    try {
      await hub.revokeRule(rule.id);
      setRules((have) => have?.filter((r) => r.id !== rule.id) ?? have);
      setAsked(null);
      toast(W.toast);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setBusy(false);
    }
  };

  const now = Date.now() / 1000;
  return (
    <div className="page nod-page">
      <header className="pagehead">
        <h1>Approvals and asks</h1>
      </header>
      <ApprovalTabs on="always" />
      {rules === null ? (
        failed ? (
          <div className="empty-card">
            <Icon name="shield" size={24} />
            <strong>{W.failed}</strong>
            <button type="button" className="button" onClick={load}>
              {W.retry}
            </button>
          </div>
        ) : null
      ) : !rules.length ? (
        <div className="empty-card">
          <Icon name="shield" size={24} />
          <strong>{W.none}</strong>
        </div>
      ) : (
        <div className="stack-list">
          {rules.map((rule) => (
            <article key={rule.id} className="nod-card standing-card">
              <div>
                <h2>{rule.label}</h2>
                <div className="nod-card-meta">
                  <span>{fill(W.since, { day: rule.since })}</span>
                  <span>{rule.uses ? (rule.uses === 1 ? W.used_once : fill(W.used_many, { n: rule.uses })) : W.used_never}</span>
                  {rule.last_used ? <span>{fill(W.last, { ago: ago(rule.last_used, now) })}</span> : null}
                </div>
              </div>
              {asked === rule.id ? (
                <span className="buttons">
                  <button type="button" className="button" disabled={busy} onClick={() => setAsked(null)} autoFocus>
                    {W.keep}
                  </button>
                  <button type="button" className="button danger" disabled={busy} onClick={() => stop(rule)}>
                    {W.stop_sure}
                  </button>
                </span>
              ) : (
                <button type="button" className="button" onClick={() => setAsked(rule.id)}>
                  {W.stop}
                </button>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
