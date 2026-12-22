import type { AccountKind, Agenda as Planned, CalendarAccount, Door, SignInStart } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { copyText } from "../../lib/copy";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { named } from "../connections/lists";
import { Agenda } from "./Agenda";
import { added, FEED_SETTINGS, PROVIDERS, sample, signs, type Provider } from "./lists";
import { WORDS } from "./words";

const W = WORDS.walk;
type Page = "promise" | "steps" | "fields" | "sign";

/** Walks him through connecting one kind of calendar, one thing at a time. What he types lives only here. */
export function Walk({ kind, account, agenda, before, onClose, onSave }: { kind: AccountKind; account?: CalendarAccount; agenda: Planned | null; before: CalendarAccount[]; onClose: () => void; onSave: (work: () => Promise<CalendarAccount[]>) => Promise<CalendarAccount[]> }) {
  const { hub } = useHub();
  const toast = useToast();
  const [page, setPage] = useState<Page>(account ? "sign" : "promise");
  const [provider, setProvider] = useState<Provider>("icloud");
  const [door, setDoor] = useState<Door | null>(null);
  const [started, setStarted] = useState<SignInStart | null>(null);
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const here = useRef(true);
  const title = useRef<HTMLHeadingElement>(null);
  const idea = WORDS.ideas.find((i) => i.kind === kind)!;
  const name = account?.name ?? idea.name;
  const own = kind === "caldav";
  const text = (key: string) => (typed[key] ?? "").trim();
  const address = text("address") || (own ? PROVIDERS[provider].address : "");

  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  useEffect(() => {
    if (!title.current?.closest("dialog")?.querySelector("[data-first]:focus")) title.current?.focus();
  }, [page]);

  const run = useCallback(async (work: () => Promise<unknown>) => {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (e) {
      if (here.current) setProblem(errorText(e));
    }
    if (here.current) setBusy(false);
  }, []);
  const go = (next: Page) => {
    setProblem("");
    setPage(next);
  };
  const begin = useCallback(
    (with_: { client?: string; secret?: string } = {}) =>
      run(async () => {
        if (!signs(kind)) return;
        const found = await hub.signInCalendars({ kind, page: window.location.origin, ...(account ? { id: account.id } : {}), ...with_ });
        if (!here.current) return;
        setStarted(found);
        setPage("sign");
      }),
    [run, hub, kind, account],
  );

  const knock = useCallback(async () => {
    if (!signs(kind)) return null;
    const found = (await hub.calendarDoors(window.location.origin))[kind];
    if (here.current) setDoor(found);
    return found;
  }, [hub, kind]);

  const first = useRef(true);
  useEffect(() => {
    if (!first.current) return;
    first.current = false;
    if (account) void begin();
    else if (signs(kind)) void run(knock);
  }, [account, begin, kind, knock, run]);

  const steps = kind === "google" ? (door?.paste ? W.google_paste : W.google) : kind === "outlook" ? W.outlook : own ? W[provider] : W.ics;
  const link = own ? PROVIDERS[provider].open : kind === "ics" ? FEED_SETTINGS : (door?.open ?? "");
  const opens = own ? (provider === "other" ? "" : W.open[provider]) : W.open[kind as "google" | "outlook" | "ics"];
  const pasted = kind === "outlook" || (kind === "google" && !door?.paste);
  const ready =
    page === "promise" || page === "steps" ? true : page === "sign" ? !!started?.paste && !!text("ended") : own ? !!address && !!text("user") && !!text("password") : signs(kind) ? !!text("client") && (kind === "outlook" || !!text("secret")) : !!address;

  const next = async () => {
    if (!ready || busy) return;
    if (page === "promise") {
      let there = door;
      if (signs(kind) && !there) await run(async () => (there = await knock()));
      if (signs(kind) && !there) return;
      return there?.known && kind === "outlook" ? begin() : go("steps");
    }
    if (page === "steps") return go("fields");
    await run(async () => {
      let found: CalendarAccount[];
      if (page === "sign") found = await onSave(() => hub.endCalendarSignIn(text("ended")));
      else if (signs(kind)) return begin({ client: text("client"), ...(kind === "google" ? { secret: text("secret") } : {}) });
      else {
        const called = own ? (provider === "other" ? "" : W.providers[provider]) : text("name");
        found = await onSave(() => hub.addCalendars({ kind: own ? "caldav" : "ics", address, ...(called ? { name: called } : {}), ...(own ? { user: text("user"), password: text("password") } : {}) }));
      }
      if (!here.current) return;
      toast(named(WORDS.added, added(before, found)?.name ?? name));
      onClose();
    });
  };
  const field = (key: string, label: string, more: { secret?: boolean; mono?: boolean; hint?: string; first?: boolean; value?: string } = {}) => (
    <label className="plan-field wide">
      <span>{label}</span>
      <input
        className={`input ${more.mono ? "mono" : ""}`}
        type={more.secret ? "password" : "text"}
        autoComplete={more.secret ? "new-password" : "off"}
        data-1p-ignore
        data-first={more.first || undefined}
        autoFocus={more.first}
        spellCheck={false}
        placeholder={more.hint}
        value={typed[key] ?? more.value ?? ""}
        disabled={busy}
        onChange={(e) => {
          setTyped((t) => ({ ...t, [key]: e.target.value }));
          setProblem("");
        }}
      />
    </label>
  );
  const back = page === "steps" ? (account ? "sign" : "promise") : page === "fields" ? "steps" : page === "sign" ? (account || door?.known ? "steps" : "fields") : null;
  /** Back to the steps from a sign in the hub had an app for: he can bring another. */
  const goBack = () => {
    if (!back) return;
    if (page === "sign" && !door) void run(async () => (await knock()) && here.current && setPage(back));
    else go(back);
  };

  return (
    <Modal label={named(account ? W.again : W.title, name)} className="plan-modal" onClose={() => (busy ? undefined : onClose())}>
      <form
        className="plan-form"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          void next();
        }}
      >
        <header>
          <h2 ref={title} tabIndex={-1}>
            {named(account ? W.again : W.title, name)}
          </h2>
          <button type="button" className="ghost" disabled={busy} onClick={onClose} aria-label={W.close} title={W.close}>
            <Icon name="close" size={16} />
          </button>
        </header>
        {page === "promise" ? (
          <div className="cal-walk">
            <div className="cal-look" aria-hidden>
              <Agenda agenda={agenda?.entries.length ? { ...agenda, entries: agenda.entries.slice(0, 4) } : sample(agenda?.today)} />
            </div>
            <ul className="payoff">
              {(kind === "ics" ? W.promises_read : W.promises).map((words) => (
                <li key={words}>
                  <Icon name="done" /> {words}
                </li>
              ))}
            </ul>
          </div>
        ) : page === "steps" ? (
          <div className="cal-walk">
            {own ? (
              <div className="pill-tabs plan-kinds" role="tablist">
                {(Object.keys(PROVIDERS) as Provider[]).map((id) => (
                  <button key={id} type="button" role="tab" aria-selected={provider === id} className={`pill-tab ${provider === id ? "on" : ""}`} onClick={() => {
                      setProvider(id);
                      setTyped({});
                    }}>
                    {W.providers[id]}
                  </button>
                ))}
              </div>
            ) : null}
            {link ? (
              <a className="button primary link-door" href={link} target="_blank" rel="noreferrer">
                {opens}
                <Icon name="open" size={14} />
              </a>
            ) : null}
            <ol className="cal-steps">
              {steps.map((words, i) => (
                <li key={words}>
                  <span>{words}</span>
                  {pasted && door && i === 2 ? (
                    <span className="cal-copy">
                      <code>{door.back}</code>
                      <button type="button" className="button small" onClick={() => void copyText(door.back).then((ok) => ok && toast(W.copied))}>
                        {W.copy}
                      </button>
                    </span>
                  ) : null}
                </li>
              ))}
            </ol>
          </div>
        ) : page === "fields" ? (
          <div className="plan-body">
            {signs(kind) ? (
              <>
                {field("client", W.client[kind], { mono: true, first: true, hint: kind === "google" ? "1234567890-abc.apps.googleusercontent.com" : "00000000-0000-0000-0000-000000000000" })}
                {kind === "google" ? field("secret", W.secret, { mono: true, secret: true }) : null}
              </>
            ) : own ? (
              <>
                {field("address", W.address, { mono: true, value: PROVIDERS[provider].address, first: provider === "other", hint: "https://cloud.example.com/remote.php/dav" })}
                {field("user", W.user[provider], { first: provider !== "other" })}
                {field("password", W.password, { mono: true, secret: true })}
              </>
            ) : (
              <>
                {field("address", W.secret_address, { mono: true, first: true, secret: true })}
                {field("name", W.name)}
              </>
            )}
          </div>
        ) : (
          <div className="cal-walk">
            {started ? (
              <>
                <a className="button primary link-door" href={started.url} target="_blank" rel="noreferrer">
                  {named(W.sign_in, started.at)}
                  <Icon name="open" size={14} />
                </a>
                {kind === "google" ? (
                  <ul className="payoff">
                    <li>
                      <Icon name="done" /> {W.tick}
                    </li>
                  </ul>
                ) : null}
                {started.paste ? field("ended", W.ended_on, { mono: true, hint: "http://127.0.0.1:8755/v1/calendars/signed-in?code=" }) : null}
              </>
            ) : null}
          </div>
        )}
        <footer>
          {problem ? (
            <span className="plan-problem" role="alert">
              {problem}
            </span>
          ) : null}
          {back ? (
            <button type="button" className="button" disabled={busy} onClick={goBack}>
              {W.back}
            </button>
          ) : null}
          {page === "sign" && (started || problem) ? (
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() => {
                setStarted(null);
                setTyped((t) => ({ ...t, ended: "" }));
                void begin(text("client") ? { client: text("client"), secret: text("secret") } : {});
              }}
            >
              {W.anew}
            </button>
          ) : null}
          {page === "sign" && !started?.paste ? null : (
            <button type="submit" className="button primary" disabled={!ready || busy}>
              {busy ? W.checking : page === "promise" ? W.start : page === "sign" ? W.done : page === "fields" && !signs(kind) ? W.connect : W.go_on}
            </button>
          )}
        </footer>
      </form>
    </Modal>
  );
}
