import type { HistoryLine, Section } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { excerpt, wordsOf } from "../../lib/find";
import { clock, day, fullDate, sameDay } from "../../lib/format";
import { errorText, useHub } from "../../lib/hub";
import { routeHash } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { fill, WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Marked } from "../../ui/Marked";
import { roomOf } from "./history";

const W = WORDS.search;
const PAGE = 40;
const WHO = [
  { id: "", name: W.everyone },
  { id: "diablo", name: "Diablo" },
  { id: "milim", name: "Milim" },
];
const CHANNELS = [
  { id: "", name: W.any_channel },
  { id: "voice", name: W.channel_voice },
  { id: "web", name: W.channel_web },
  { id: "phone", name: W.channel_phone },
  { id: "telegram", name: W.channel_telegram },
  { id: "schedule", name: W.channel_schedule },
];

export function Search({ q, rooms }: { q: string; rooms: Section[] }) {
  const { hub } = useHub();
  const toast = useToast();
  const [query, setQuery] = useState(q);
  const [persona, setPersona] = useState("");
  const [channel, setChannel] = useState("");
  const [found, setFound] = useState<HistoryLine[] | null>(null);
  const [asked, setAsked] = useState("");
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const ticket = useRef(0);
  const term = query.trim();

  useEffect(() => setQuery(q), [q]);

  const load = useCallback(
    (before?: number) => {
      const mine = ++ticket.current;
      setBusy(true);
      hub.history({ q: term, persona, channel, limit: PAGE, before }).then(
        (page) => {
          if (mine !== ticket.current) return;
          const lines = [...page.messages].reverse();
          setFound((have) => (before && have ? [...have, ...lines] : lines));
          setAsked(term);
          setMore(page.more);
          setBusy(false);
        },
        (e) => {
          if (mine !== ticket.current) return;
          setFound((have) => have ?? []);
          setBusy(false);
          toast(errorText(e), "fail");
        },
      );
    },
    [hub, term, persona, channel, toast],
  );

  useEffect(() => {
    // The words stay in the address, so going back from a message finds the same page.
    window.history.replaceState(window.history.state, "", routeHash({ view: "search", q: term }));
    if (!term) {
      ticket.current++;
      setFound(null);
      setMore(false);
      setBusy(false);
      return;
    }
    const timer = setTimeout(() => load(), 220);
    return () => clearTimeout(timer);
  }, [term, load]);

  const words = wordsOf(asked);

  return (
    <div className="page nod-page searchpage">
      <header className="pagehead">
        <h1>{W.title}</h1>
      </header>
      <div className="search-box search-wide">
        <Icon name="search" size={16} />
        <input
          className="input"
          type="search"
          value={query}
          placeholder={W.placeholder}
          aria-label={W.placeholder}
          onChange={(e) => setQuery(e.target.value)}
          autoFocus
        />
      </div>
      <div className="filter-toolbar">
        <Tabs options={WHO} value={persona} onChange={setPersona} />
        <Tabs options={CHANNELS} value={channel} onChange={setChannel} />
      </div>
      {!term ? null : !found ? (
        <div className="empty-card">{W.searching}</div>
      ) : !found.length ? (
        <div className="empty-card">
          <strong>{busy ? W.searching : W.none}</strong>
        </div>
      ) : (
        <div className="hits" aria-busy={busy}>
          {found.map((line, i) => (
            <div key={line.id}>
              {!i || !sameDay(found[i - 1].ts, line.ts) ? <h2 className="hits-day">{day(line.ts)}</h2> : null}
              <Hit line={line} words={words} room={rooms.find((s) => s.id === roomOf(line))} />
            </div>
          ))}
          {more ? (
            <button type="button" className="button" disabled={busy} onClick={() => load(found[found.length - 1].id)}>
              {busy ? W.searching : W.older}
            </button>
          ) : null}
        </div>
      )}
    </div>
  );
}

function Hit({ line, words, room }: { line: HistoryLine; words: string[]; room?: Section }) {
  const mine = line.role === "user";
  const body = (
    <>
      <span className="hit-head">
        <span className={`hit-who ${mine ? "" : line.persona}`}>{mine ? "You" : line.persona === "milim" ? "Milim" : "Diablo"}</span>
        <time title={fullDate(line.ts)}>{clock(line.ts)}</time>
        {room ? <span className="hit-room">{room.name}</span> : null}
      </span>
      <span className="hit-text">
        <Marked text={excerpt(line.text, words)} words={words} />
      </span>
    </>
  );
  if (!room) return <div className="hit">{body}</div>;
  return (
    <a className="hit" href={routeHash({ view: "section", id: room.id, at: line.id })} title={fill(W.open_in, { room: room.name })}>
      {body}
    </a>
  );
}

function Tabs({ options, value, onChange }: { options: { id: string; name: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="pill-tabs">
      {options.map((o) => (
        <button key={o.id} type="button" className={`pill-tab ${value === o.id ? "on" : ""}`} aria-pressed={value === o.id} onClick={() => onChange(o.id)}>
          {o.name}
        </button>
      ))}
    </div>
  );
}
