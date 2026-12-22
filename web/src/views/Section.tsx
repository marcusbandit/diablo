import type { BrainInfo, Message, Section } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import restingFace from "../../../assets/faces/resting/1.png";
import { BlockContext, Blocks, type BlockCtx } from "../blocks";
import { stopReading } from "../lib/aloud";
import { errorText, useHub } from "../lib/hub";
import { mergeMessages, newClientId, shown } from "../lib/messages";
import type { Outgoing } from "../lib/outbox";
import { readDraft, writeDraft } from "../lib/theme";
import { useToast } from "../lib/toast";
import { arrange, type Picks } from "../lib/versions";
import { Icon } from "../ui/Icon";
import type { OnMessage } from "./chat/Actions";
import { AskBanner } from "./chat/AskBanner";
import { PendingRow } from "./chat/PendingRow";
import { Rows } from "./chat/Rows";
import { SectionHead } from "./chat/SectionHead";
import { SpokenRow } from "./chat/SpokenRow";
import { SOURCE, useConversation } from "./chat/useConversation";
import { usePanel } from "./chat/usePanel";
import { useStream } from "./chat/useStream";
import { WORDS } from "./chat/words";
import { Working } from "./chat/Working";
import { Composer } from "./Composer";
import type { Target } from "./composer/Target";
import type { Turn } from "./turns";

/** One room: its conversation, the composer and its panel. Shell keys it by room, so it starts fresh in each. */
export function SectionView({
  section,
  turn,
  sections,
  go,
  brain,
  onOpenApprovals,
}: {
  section: Section;
  turn: Turn | undefined;
  sections: Section[];
  go: (sectionId: string) => void;
  brain?: BrainInfo | null;
  onOpenApprovals?: () => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const id = section.id;
  const chat = useConversation(id);
  const { messages, old, loaded, more, older, asks, again, waiting, saying, loadOlder, refresh, retry, drop } = chat;
  const { panel, put: putPanel, shown: hasPanel } = usePanel(section);
  const [showPanel, setShowPanel] = useState(false);
  const [draft, setDraft] = useState(() => readDraft(id));
  const [focusKey, setFocusKey] = useState(0);
  const [target, setTarget] = useState<Target | null>(null);
  const [picks, setPicks] = useState<Picks>({});
  const kept = useRef("");
  const { stream, inner, onScroll, follow, hold, away, toBottom } = useStream([messages, chat.pending, chat.spoken, turn, loaded, again], () => loadOlder(hold));

  useEffect(() => {
    writeDraft(id, draft);
  }, [id, draft]);

  useEffect(() => stopReading, []);

  const sendLine = chat.send;
  const send = useCallback(
    (line: Pick<Outgoing, "text"> & Partial<Outgoing>) => {
      if (!line.text.trim()) return;
      setPicks({});
      follow();
      sendLine(line);
    },
    [follow, sendLine],
  );

  const write = useCallback((text: string) => {
    setDraft(text);
    setFocusKey((k) => k + 1);
  }, []);

  /** Leaves the edit or the quote. What he had written before the edit comes back. */
  const clearTarget = useCallback(() => {
    if (target?.kind === "edit") write(kept.current);
    setTarget(null);
  }, [target, write]);

  const latest = useRef({ draft, target });
  latest.current = { draft, target };
  const on = useMemo<OnMessage>(
    () => ({
      edit: (message: Message) => {
        if (latest.current.target?.kind !== "edit") kept.current = latest.current.draft;
        setTarget({ kind: "edit", message });
        write(message.text);
      },
      reply: (message: Message) => {
        const editing = latest.current.target?.kind === "edit";
        setTarget({ kind: "reply", message });
        write(editing ? kept.current : latest.current.draft);
      },
      retry: (message: Message) => {
        setPicks({});
        retry(message);
      },
      version: (root, version) => setPicks((p) => ({ ...p, [root]: version })),
    }),
    [retry, write],
  );

  const stop = useCallback(() => {
    hub.stopTurn(id).then(
      (stopped) => !stopped && toast(WORDS.nothingRunning),
      (e) => toast(errorText(e), "fail"),
    );
  }, [hub, id, toast]);

  const ctx = useMemo<BlockCtx>(
    () => ({
      hub,
      section: id,
      act: async (body) => {
        try {
          const out = await hub.act(body, id);
          if (out.panel) putPanel(out.panel);
          if (out.message && out.message !== "done") toast(out.message);
          return true;
        } catch (e) {
          toast(errorText(e), "fail");
          return false;
        }
      },
      say: (text, now) => {
        if (now) send({ text });
        else write(text);
      },
      open: (moduleId) => {
        const target = sections.find((s) => s.panels?.includes(moduleId) && s.id !== id) ?? sections.find((s) => s.panels?.includes(moduleId));
        if (target) go(target.id);
      },
      answer: async (qid, answer) => {
        follow();
        try {
          await hub.answerAndWait(qid, answer, newClientId(), SOURCE);
          await refresh();
          return true;
        } catch (e) {
          toast(errorText(e), "fail");
          return false;
        }
      },
    }),
    [hub, id, toast, send, write, sections, go, refresh, follow, putPanel],
  );

  // What a line on its way replaces is out of sight from the moment he sends it.
  const cut = Math.min(...chat.pending.filter((p) => p.state === "sending" && p.edits != null).map((p) => p.edits as number), Infinity);
  const visible = useMemo(() => shown(messages).filter((m) => m.id < cut && m.id !== again), [messages, cut, again]);
  const rows = useMemo(() => arrange(visible, old.length ? mergeMessages(old, messages) : messages, picks), [visible, old, messages, picks]);

  return (
    <BlockContext.Provider value={ctx}>
      <div className={`sectionview ${hasPanel ? "has-panel" : ""} ${hasPanel && showPanel ? "panel-open" : ""}`} style={{ "--section": section.accent } as React.CSSProperties}>
        <SectionHead section={section} turn={turn} hasPanel={hasPanel} showPanel={showPanel} onPanel={() => setShowPanel((s) => !s)} />
        <div className="sectionbody">
          <div className="chatcol">
            <AskBanner asks={asks} onReview={onOpenApprovals} />
            <div className="stream" ref={stream} onScroll={onScroll}>
              <div className="streaminner" ref={inner}>
                {loaded && !more ? <div className="streamstart">The start of {section.name}</div> : null}
                {older ? <div className="streamstart">Reading older messages</div> : null}
                <Rows rows={rows} busy={!!turn || again !== null} on={on} />
                {waiting.map((p) => (
                  <PendingRow key={p.clientId} line={p} onRetry={() => send(p)} onDrop={() => drop(p.clientId)} />
                ))}
                {saying.map((s) => (
                  <SpokenRow key={s.clientId} line={s} />
                ))}
                {turn ? <Working turn={turn} /> : null}
                {loaded && !visible.length && !waiting.length && !saying.length && !turn ? (
                  <div className="emptystate">
                    <span className="face" style={{ maskImage: `url("${restingFace}")` }} />
                    <h2>How may I help, sir?</h2>
                  </div>
                ) : null}
              </div>
              {away ? (
                <button type="button" className="tolatest" onClick={toBottom} title={WORDS.toLatest} aria-label={WORDS.toLatest}>
                  <Icon name="down" size={18} />
                </button>
              ) : null}
            </div>
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={(text, attachments) => {
                setDraft(target?.kind === "edit" ? kept.current : "");
                setTarget(null);
                send({
                  text,
                  attachments,
                  edits: target?.kind === "edit" ? target.message.id : undefined,
                  replyTo: target?.kind === "reply" ? target.message.id : undefined,
                });
              }}
              running={!!turn}
              onStop={stop}
              placeholder={id === "diablo" ? "Talk to Diablo" : `Talk about ${section.name}`}
              focusKey={focusKey}
              sectionKey={id}
              brain={brain}
              target={target}
              onClearTarget={clearTarget}
            />
          </div>
          {hasPanel ? (
            <aside className="panel" aria-label={`${section.name} panel`}>
              {panel.length ? <Blocks blocks={panel} /> : <div className="empty-line">Reading the panel</div>}
            </aside>
          ) : null}
        </div>
      </div>
    </BlockContext.Provider>
  );
}
