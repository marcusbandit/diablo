import type { Talk } from "@diablo/hub";
import { useEffect, useState, type FormEvent } from "react";
import { countdown } from "../../lib/format";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Lines } from "./Lines";
import { WORDS as W } from "./words";

/** How long it has gone on, ticking. */
export function Lasted({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, []);
  return <time className="talk-lasted">{countdown(Math.max(0, now - since))}</time>;
}

export const called = (talk: Talk): string => fill(talk.began ? (W.with[talk.kind] ?? "{name}") : W.rings, { name: talk.title });

/** A conversation while it goes on: the words, a line for Diablo to say, and the end of it. */
export function LiveTalk({ talk }: { talk: Talk }) {
  const { hub } = useHub();
  const toast = useToast();
  const [text, setText] = useState("");
  const run = (work: Promise<void>) => void work.catch((e: unknown) => toast(errorText(e), "fail"));
  const say = (e: FormEvent) => {
    e.preventDefault();
    const line = text.trim();
    if (!line) return;
    setText("");
    run(hub.sayInTalk(talk.id, line));
  };
  return (
    <article className="nod-card talk-live">
      <header>
        <span className="pulse" aria-hidden />
        <b>{called(talk)}</b>
        {talk.began ? <Lasted since={talk.began} /> : null}
        <button type="button" className="button danger" onClick={() => run(hub.endTalk(talk.id))}>
          {W.hang_up[talk.kind] ?? W.hang_up.call}
        </button>
      </header>
      {talk.began ? (
        <>
          <Lines talk={talk} />
          <form className="talk-say" onSubmit={say}>
            <input className="input" value={text} maxLength={400} aria-label={W.say_field} placeholder={W.say_field} onChange={(e) => setText(e.target.value)} />
            <button type="submit" className="button primary" disabled={!text.trim()}>
              {W.say}
            </button>
          </form>
        </>
      ) : null}
    </article>
  );
}
