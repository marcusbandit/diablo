import type { Talk, TalkLine, TalkNow } from "@diablo/hub";
import { useEffect, useRef } from "react";
import { WORDS as W } from "./words";

const NEAR = 60;

const named = (line: { who?: TalkLine["who"]; name?: string }, title: string) => (line.who === "he" ? W.he : line.who === "owner" ? W.you : line.name || title || W.they);

function Line({ line, title, now }: { line: TalkNow; title: string; now?: boolean }) {
  if (line.who === "note") return <li className="talk-note">{line.text}</li>;
  return (
    <li className={`talk-line ${line.who === "they" ? "they" : "he"} ${line.who === "owner" ? "owner" : ""} ${now ? "now" : ""}`}>
      <b>{named(line, title)}</b>
      <span>{line.text}</span>
    </li>
  );
}

/** What was said, theirs on the left and his on the right, with what is being said right now at the end. */
export function Lines({ talk }: { talk: Talk }) {
  const list = useRef<HTMLOListElement>(null);
  const below = useRef(true);
  const last = `${talk.lines.length} ${talk.now.text ?? ""}`;
  useEffect(() => {
    const el = list.current;
    if (el && below.current) el.scrollTop = el.scrollHeight;
  }, [last]);
  return (
    <ol
      ref={list}
      className="talk-lines"
      aria-live={talk.live ? "polite" : undefined}
      onScroll={(e) => {
        const el = e.currentTarget;
        below.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR;
      }}
    >
      {talk.lines.map((line) => (
        <Line key={line.id} line={line} title={talk.kind === "call" ? talk.title : ""} />
      ))}
      {talk.now.text ? <Line line={talk.now} title={talk.kind === "call" ? talk.title : ""} now /> : null}
    </ol>
  );
}
