import type { SaidHistory, SaidStanding } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ago, fullDate } from "../lib/format";
import { errorText, useHub, useHubEvents } from "../lib/hub";
import { useToast } from "../lib/toast";
import { howSaid, inOrder, KINDS, RIGHT } from "../lib/tone";
import { Icon } from "../ui/Icon";
import { ToneGraph } from "../ui/ToneGraph";
import { WordExamples } from "./practice/WordExamples";

export function Japanese() {
  const { hub } = useHub();
  const toast = useToast();
  const [said, setSaid] = useState<Record<string, SaidStanding> | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [history, setHistory] = useState<SaidHistory | null>(null);

  const load = useCallback(() => {
    hub.said().then(
      (found) => {
        setSaid(found);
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
    if (e.kind === "message" || e.kind === "coach") load();
  });

  const words = useMemo(() => inOrder(said ?? {}), [said]);
  const open = words.find((one) => one.word === picked) ?? words[0] ?? null;

  const asked = useRef(0);
  const { word, at } = open ?? { word: "", at: 0 };
  useEffect(() => {
    const ticket = ++asked.current;
    if (!word) return;
    hub.saidHistory(word).then(
      (found) => ticket === asked.current && setHistory(found),
      (e) => ticket === asked.current && toast(errorText(e), "fail"),
    );
  }, [hub, toast, word, at]);

  const list = useRef<HTMLDivElement>(null);
  const tapped = useRef(false);
  useEffect(() => {
    if (!tapped.current || history?.word !== word) return;
    tapped.current = false;
    list.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [history, word]);
  const pick = (one: string) => {
    tapped.current = true;
    setPicked(one);
    if (one === word) setHistory((found) => found && { ...found });
  };

  const now = Date.now() / 1000;
  return (
    <div className="page nod-page">
      <header className="pagehead">
        <h1>Japanese</h1>
      </header>
      {said === null && failed ? (
        <div className="empty-card">
          <strong>Your words could not be loaded</strong>
          <button type="button" className="button" onClick={load}>Try again</button>
        </div>
      ) : said === null ? (
        <div className="empty-card">Loading your words</div>
      ) : !open ? (
        <div className="empty-card">
          <Icon name="mic" size={24} />
          <strong>Nothing said in practice yet</strong>
        </div>
      ) : (
        <div className="memory-grid said-grid">
          <div className="memory-list">
            {words.map((one) => (
              <button key={one.word} type="button" className={`memory-row ${one.word === word ? "on" : ""}`} aria-current={one.word === word ? "true" : undefined} onClick={() => pick(one.word)}>
                <span className="memory-row-text" lang="ja">{one.word}</span>
                <span className={`memory-row-meta ${one.last === "off" ? "tone-bad" : "tone-good"}`}>{howSaid(one)}</span>
              </button>
            ))}
          </div>
          <div className="said-list" ref={list}>
            <WordExamples word={word} />
            {history?.word === word
              ? [...history.said].reverse().map((line) => (
                  <section key={line.id} className="nod-card">
                    <div className="memory-detail-head">
                      <strong className={line.right ? "tone-good" : "tone-bad"}>{line.right ? RIGHT : KINDS[line.problem] ?? ""}</strong>
                      <span className="muted-text" title={fullDate(line.at)}>{ago(line.at, now)}</span>
                    </div>
                    {line.phrases?.length ? <ToneGraph line={line} /> : null}
                    <div className="tone-key">
                      <span className="his">Your voice</span>
                      <span className="target">Tokyo target</span>
                    </div>
                  </section>
                ))
              : null}
          </div>
        </div>
      )}
    </div>
  );
}
