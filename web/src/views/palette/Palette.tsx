import type { HistoryLine } from "@diablo/hub";
import { useEffect, useMemo, useRef, useState } from "react";
import { excerpt, wordsOf } from "../../lib/find";
import { fill, WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Keys } from "../../ui/Keys";
import { Marked } from "../../ui/Marked";
import { Modal } from "../../ui/Modal";
import { roomOf } from "../search/history";
import { matching, type PaletteContext, type PaletteEntry, type PaletteGroup } from "./registry";
import { panelFor, SHORTCUTS } from "./shortcuts";
import { SOURCES } from "./sources";
import { openPanel, usePanel } from "./store";

const W = WORDS.palette;
const HITS = 6;

/** The palette and the shortcut list, with the keys that open them. */
export function PaletteHost({ context }: { context: PaletteContext }) {
  const panel = usePanel();
  const now = useRef(panel);
  now.current = panel;
  const inRoom = useRef(false);
  inRoom.current = context.route.view === "section";
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const wanted = panelFor(e);
      if (!wanted || (wanted === "find" && !inRoom.current)) return;
      e.preventDefault();
      if (!e.repeat) openPanel(now.current === wanted ? null : wanted);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  if (panel === "palette") return <Palette context={context} />;
  if (panel === "shortcuts") return <Shortcuts />;
  return null;
}

type Loaded = PaletteGroup & { typedOnly?: boolean };

function Palette({ context }: { context: PaletteContext }) {
  const [query, setQuery] = useState("");
  const [loaded, setLoaded] = useState<Record<string, PaletteEntry[]>>({});
  const [hits, setHits] = useState<HistoryLine[]>([]);
  const [at, setAt] = useState<string | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const latest = useRef(context);
  latest.current = context;
  const { hub, go, rooms, screens, sections } = context;
  const term = query.trim();
  const typed = term !== "";

  useEffect(() => {
    let gone = false;
    for (const source of SOURCES) {
      if (source.typedOnly && !typed) continue;
      Promise.resolve()
        .then(() => source.entries(latest.current))
        .then(
          (entries) => !gone && setLoaded((have) => ({ ...have, [source.id]: entries })),
          () => {},
        );
    }
    return () => {
      gone = true;
    };
  }, [rooms, screens, typed]);

  useEffect(() => {
    setHits([]);
    if (term.length < 2) return;
    let gone = false;
    const timer = setTimeout(() => {
      hub.history({ q: term, limit: HITS }).then(
        (page) => !gone && setHits([...page.messages].reverse()),
        () => {},
      );
    }, 180);
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  }, [hub, term]);

  const words = useMemo(() => wordsOf(term), [term]);
  const groups = useMemo(() => {
    const all: Loaded[] = SOURCES.map((s) => ({ id: s.id, title: s.title, typedOnly: s.typedOnly, entries: loaded[s.id] ?? [] }));
    const out = matching(all, term);
    if (!term) return out;
    const messages: PaletteEntry[] = hits.map((line) => {
      const room = sections.find((s) => s.id === roomOf(line));
      return {
        id: String(line.id),
        title: excerpt(line.text, words, 110, 16),
        icon: "chat",
        note: room?.name,
        run: () => go(room ? { view: "section", id: room.id, at: line.id } : { view: "search", q: term }),
      };
    });
    // First, so that hits which arrive later never move it from under the selection.
    messages.unshift({ id: "all", title: fill(W.search_all, { q: term }), icon: "search", run: () => go({ view: "search", q: term }) });
    return [...out, { id: "messages", title: W.group_messages, entries: messages }];
  }, [loaded, hits, term, words, sections, go]);

  const flat = useMemo(() => groups.flatMap((g) => g.entries.map((entry) => ({ key: `${g.id}-${entry.id}`, entry }))), [groups]);
  const here = Math.max(0, flat.findIndex((x) => x.key === at));
  const current = flat[here];

  useEffect(() => setAt(null), [term]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [current?.key]);

  const close = () => openPanel(null);
  const pick = (entry: PaletteEntry) => {
    close();
    entry.run();
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.nativeEvent.isComposing || !flat.length) return;
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step) {
      e.preventDefault();
      setAt(flat[(here + step + flat.length) % flat.length].key);
    } else if (e.key === "Enter" && current) {
      e.preventDefault();
      pick(current.entry);
    }
  };

  let index = -1;
  return (
    <Modal label={W.open} className="palette" onClose={close}>
      <div className="palette-field">
        <Icon name="search" size={17} />
        <input
          type="text"
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-list"
          aria-activedescendant={current ? `palette-${current.key}` : undefined}
          aria-label={W.placeholder}
          placeholder={W.placeholder}
          value={query}
          spellCheck={false}
          autoComplete="off"
          autoFocus
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKey}
        />
        <Keys keys="Esc" />
      </div>
      <div className="palette-list" id="palette-list" role="listbox" aria-label={W.open} ref={list}>
        {groups.map((g) => (
          <div key={g.id} role="group" aria-label={g.title}>
            <div className="palette-group" aria-hidden>
              {g.title}
            </div>
            {g.entries.map((entry) => {
              const mine = ++index;
              const key = flat[mine].key;
              return (
                <div
                  key={entry.id}
                  id={`palette-${key}`}
                  role="option"
                  aria-selected={mine === here}
                  className="palette-row"
                  onMouseMove={() => mine !== here && setAt(key)}
                  onClick={() => pick(entry)}
                >
                  <Icon name={entry.icon} size={16} />
                  <span className="palette-title">
                    <Marked text={entry.title} words={entry.id === "all" ? [] : words} />
                  </span>
                  {entry.note ? <span className="palette-note">{entry.note}</span> : null}
                  {entry.keys ? <Keys keys={entry.keys} /> : null}
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </Modal>
  );
}

function Shortcuts() {
  return (
    <Modal label={WORDS.shortcuts.title} className="shortcuts" onClose={() => openPanel(null)}>
      <header>
        <h2>{WORDS.shortcuts.title}</h2>
        <button type="button" className="ghost" onClick={() => openPanel(null)} aria-label={WORDS.shortcuts.close} title={WORDS.shortcuts.close}>
          <Icon name="close" />
        </button>
      </header>
      {SHORTCUTS.map((group) => (
        <section key={group.title}>
          <h3>{group.title}</h3>
          <dl>
            {group.keys.map((s) => (
              <div key={s.keys}>
                <dt>{s.does}</dt>
                <dd>
                  <Keys keys={s.keys} />
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </Modal>
  );
}

export function PaletteButton() {
  return (
    <button type="button" className="nav-link palette-open" onClick={() => openPanel("palette")} title={W.open}>
      <Icon name="search" size={16} />
      <span className="nav-label">{W.open}</span>
      <span className="nav-label palette-keys">
        <Keys keys="Ctrl K" />
      </span>
    </button>
  );
}
