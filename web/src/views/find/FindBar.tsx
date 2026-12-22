import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { fill, WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { openPanel } from "../palette/store";

const W = WORDS.find;
const PAGE = 100;

export type Found = { query: string; at: number | null };

/** Finds words in the whole of one room, the newest message first. `onFound` brings a message into view. */
export function FindBar({ room, onFound }: { room: string; onFound: (found: Found) => void }) {
  const { hub } = useHub();
  const toast = useToast();
  const [query, setQuery] = useState("");
  const [ids, setIds] = useState<number[] | null>(null);
  const [more, setMore] = useState(false);
  const [at, setAt] = useState(0);
  const ticket = useRef(0);
  const bar = useRef<HTMLDivElement>(null);
  const before = useRef<Element | null>(null);
  const term = query.trim();

  // The palette gives the focus back when it closes, so it is taken after that, and given back in turn.
  useEffect(() => {
    before.current = document.activeElement;
    bar.current?.querySelector("input")?.focus();
  }, []);
  useLayoutEffect(() => {
    const el = bar.current;
    return () => {
      if (el?.contains(document.activeElement) && before.current instanceof HTMLElement) before.current.focus();
    };
  }, []);

  useEffect(() => () => onFound({ query: "", at: null }), [onFound]);

  useEffect(() => {
    const mine = ++ticket.current;
    setIds(null);
    setMore(false);
    if (!term) return onFound({ query: "", at: null });
    const timer = setTimeout(() => {
      hub.history({ q: term, section: room, limit: PAGE }).then(
        (page) => {
          if (mine !== ticket.current) return;
          const found = page.messages.map((m) => m.id).reverse();
          setIds(found);
          setMore(page.more);
          setAt(0);
          onFound({ query: term, at: found[0] ?? null });
        },
        (e) => mine === ticket.current && toast(errorText(e), "fail"),
      );
    }, 220);
    return () => clearTimeout(timer);
  }, [hub, room, term, onFound, toast]);

  const step = useCallback(
    async (by: number) => {
      if (!ids?.length) return;
      let list = ids;
      if (by > 0 && at === ids.length - 1 && more) {
        const mine = ticket.current;
        try {
          const page = await hub.history({ q: term, section: room, limit: PAGE, before: ids[ids.length - 1] });
          if (mine !== ticket.current) return;
          list = [...ids, ...page.messages.map((m) => m.id).reverse()];
          setIds(list);
          setMore(page.more);
        } catch (e) {
          toast(errorText(e), "fail");
          return;
        }
      }
      const next = (at + by + list.length) % list.length;
      setAt(next);
      onFound({ query: term, at: list[next] });
    },
    [hub, room, term, ids, at, more, onFound, toast],
  );

  const some = !!ids?.length;
  return (
    <div
      className="findbar"
      role="search"
      ref={bar}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !e.nativeEvent.isComposing) openPanel(null);
      }}
    >
      <Icon name="search" size={15} />
      <input
        type="text"
        value={query}
        placeholder={W.placeholder}
        aria-label={W.placeholder}
        spellCheck={false}
        autoComplete="off"
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === "Enter" || e.key === "ArrowUp" || e.key === "ArrowDown") {
            e.preventDefault();
            step(e.key === "ArrowDown" || (e.key === "Enter" && e.shiftKey) ? -1 : 1);
          }
        }}
      />
      <span className="findcount" role="status">
        {ids === null ? "" : some ? fill(W.count, { n: at + 1, total: `${ids.length}${more ? "+" : ""}` }) : W.none}
      </span>
      <button type="button" className="ghost up" disabled={!some} onClick={() => step(1)} title={W.previous} aria-label={W.previous}>
        <Icon name="chevron" size={15} />
      </button>
      <button type="button" className="ghost down" disabled={!some} onClick={() => step(-1)} title={W.next} aria-label={W.next}>
        <Icon name="chevron" size={15} />
      </button>
      <button type="button" className="ghost" onClick={() => openPanel(null)} title={W.close} aria-label={W.close}>
        <Icon name="close" size={15} />
      </button>
    </div>
  );
}
