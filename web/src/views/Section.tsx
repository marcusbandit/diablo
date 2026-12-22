import type { BrainInfo, Message, Section } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import restingFace from "../../../assets/faces/resting/1.png";
import { BlockContext, Blocks, type BlockCtx } from "../blocks";
import { stopReading } from "../lib/aloud";
import { changes, loadDraft, saveDraft, type Target } from "../lib/draft";
import { errorText, useHub } from "../lib/hub";
import { clientIdOf, filesOf, mergeMessages, newClientId } from "../lib/messages";
import type { Outgoing } from "../lib/outbox";
import { useToast } from "../lib/toast";
import { arrange, standing, type Picks } from "../lib/versions";
import { Icon } from "../ui/Icon";
import type { OnMessage } from "./chat/Actions";
import { AskBanner } from "./chat/AskBanner";
import { Lineup, type Lined } from "./chat/Lineup";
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
import { runningIn, type Turn } from "./turns";

/** One room: its conversation, the composer and its panel. Shell keys it by room, so it starts fresh in each. */
export function SectionView({
  section,
  turns,
  sections,
  go,
  brain,
  onOpenApprovals,
}: {
  section: Section;
  turns: Turn[];
  sections: Section[];
  go: (sectionId: string) => void;
  brain?: BrainInfo | null;
  onOpenApprovals?: () => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const id = section.id;
  const chat = useConversation(id);
  const turn = runningIn(turns, id);
  const { messages, old, loaded, more, older, asks, again, waiting, saying, answered, loadOlder, refresh, retry, drop, queue } = chat;
  const { panel, put: putPanel, shown: hasPanel } = usePanel(section);
  const [showPanel, setShowPanel] = useState(false);
  const [saved] = useState(() => loadDraft(id));
  const [draft, setDraft] = useState(saved.text);
  const [focusKey, setFocusKey] = useState(0);
  const [target, setTarget] = useState<Target | null>(saved.target);
  const [picks, setPicks] = useState<Picks>({});
  const kept = useRef(saved.aside);
  const latest = useRef({ draft, target });
  latest.current = { draft, target };
  const { stream, inner, onScroll, follow, hold, away, toBottom } = useStream([messages, chat.pending, queue.lines, chat.spoken, turns, loaded, again], () => loadOlder(hold));

  useEffect(() => {
    saveDraft(id, { text: draft, target, aside: kept.current });
  }, [id, draft, target]);

  useEffect(() => () => stopReading(), []);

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
  const { edit: editQueued } = queue;
  const clearTarget = useCallback(() => {
    if (changes(target)) write(kept.current);
    if (target?.kind === "queued" && !target.held) editQueued(target.clientId, { held: false });
    setTarget(null);
  }, [target, write, editQueued]);

  /** Takes a new target, leaving the one before it. */
  const aim = useCallback(
    (next: Target) => {
      const { draft: written, target: was } = latest.current;
      if (was?.kind === "queued" && !was.held) editQueued(was.clientId, { held: false });
      if (!changes(was)) kept.current = written;
      setTarget(next);
      write(changes(next) ? next.message.text : kept.current);
      if (next.kind !== "queued" || next.held) return;
      editQueued(next.clientId, { held: true }).then((done) => {
        const { target: now } = latest.current;
        if (done === "ok" || now?.kind !== "queued" || now.clientId !== next.clientId) return;
        // He is at it already, or it cannot be held back: there is nothing to edit.
        setTarget(null);
        write(kept.current);
      });
    },
    [editQueued, write],
  );

  const on = useMemo<OnMessage>(
    () => ({
      edit: (message: Message) => aim({ kind: "edit", message }),
      reply: (message: Message) => aim({ kind: "reply", message }),
      retry: (message: Message) => {
        setPicks({});
        retry(message);
      },
      version: (root, version) => setPicks((p) => ({ ...p, [root]: version })),
    }),
    [aim, retry],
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

  // The hub's queue: what he is at and has not stored yet, what broke off, and what still waits.
  const [running, failed, lined] = useMemo(() => {
    const stored = new Set(messages.map(clientIdOf));
    const open = queue.lines.filter((x) => !stored.has(x.client_id));
    return [open.filter((x) => x.state === "running"), open.filter((x) => x.state === "failed"), open.filter((x) => x.state === "waiting" || x.state === "held")];
  }, [messages, queue.lines]);

  // A line sent while he works goes straight to the ones that wait, before the hub has said so.
  const joining = (p: Outgoing) => p.state === "sending" && !p.now && !!turn;
  const asQueued = (p: Outgoing): Lined => ({ leaving: true, client_id: p.clientId, section: id, text: p.text, state: "waiting", error: "", created: p.ts, persona: "", source: SOURCE });

  // What a line on its way replaces is out of sight from the moment he sends it.
  const visible = useMemo(() => {
    const leaving = [...waiting.filter((p) => p.state === "sending"), ...running].flatMap((p) => p.edits ?? []);
    return standing(messages, leaving).filter((m) => m.id !== again);
  }, [messages, waiting, running, again]);
  // A finished reply gives way to the stored one the moment that is on the page.
  const live = turns.filter((t) => t.section === id && !(t.clientId && answered.has(t.clientId)) && !(t.reply && messages.some((m) => m.id === t.reply)));
  const busy = !!turn || again !== null || queue.lines.some((x) => x.state === "running") || chat.pending.some((p) => p.state === "sending");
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
                <Rows rows={rows} busy={busy} on={on} />
                {[...failed, ...running].map((x) => (
                  <PendingRow
                    key={x.client_id}
                    line={{ text: x.text, ts: x.created, state: x.state === "failed" ? "failed" : "sending", error: x.error }}
                    onRetry={() => send({ clientId: x.client_id, text: x.text, attachments: x.attachments, edits: x.edits, replyTo: x.reply_to })}
                    onDrop={() => queue.remove(x.client_id)}
                  />
                ))}
                {waiting.filter((p) => !joining(p)).map((p) => (
                  <PendingRow key={p.clientId} line={p} onRetry={() => send(p)} onDrop={() => drop(p.clientId)} />
                ))}
                {saying.map((s) => (
                  <SpokenRow key={s.clientId} line={s} />
                ))}
                {live.map((t) => (
                  <Working key={t.id} turn={t} />
                ))}
                {loaded && !visible.length && !waiting.length && !saying.length && !live.length ? (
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
            <Lineup
              lines={[...lined, ...waiting.filter(joining).map(asQueued)]}
              queue={queue}
              editing={target?.kind === "queued" ? target.clientId : null}
              joins={(x) => x.edits == null && live.some((t) => t.state !== "done" && !!t.joins && t.id !== x.alone && (t.persona || "diablo") === (x.persona || "diablo"))}
              onEdit={(x) => {
                if (target?.kind === "queued" && target.clientId === x.client_id) return;
                aim({ kind: "queued", clientId: x.client_id, held: x.state === "held", message: { id: 0, role: "user", text: x.text, ts: x.created, meta: { attachments: x.attachments?.map((file) => ({ id: file })) } } });
              }}
            />
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={(text, attachments, now) => {
                if (target?.kind === "queued") {
                  const { clientId, message } = target;
                  const files = attachments?.length ? { attachments: [...filesOf(message), ...attachments] } : {};
                  setDraft(kept.current);
                  setTarget(null);
                  editQueued(clientId, { text, held: false, ...files, ...(now ? { now } : {}) }).then((done) => {
                    if (done === "ok") return;
                    const { draft: written, target: since } = latest.current;
                    if (done === "failed" && !since) {
                      // The line still stands on the hub as it was: back to editing it, with the new words and files.
                      kept.current = written;
                      setTarget({ ...target, message: { ...message, text, meta: { ...message.meta, attachments: (files.attachments ?? filesOf(message)).map((file) => ({ id: file })) } } });
                      write(text);
                      return;
                    }
                    const both = (draft: string) => [text, draft].filter((part) => part.trim()).join("\n\n");
                    if (changes(since)) kept.current = both(kept.current);
                    else write(both(written));
                  });
                  return;
                }
                const edited = target?.kind === "edit" ? target.message : null;
                const files = [...(edited ? filesOf(edited) : []), ...(attachments ?? [])];
                setDraft(edited ? kept.current : "");
                setTarget(null);
                send({
                  text,
                  attachments: files.length ? files : undefined,
                  edits: edited?.id,
                  now,
                  replyTo: target?.kind === "reply" ? target.message.id : undefined,
                });
              }}
              running={busy}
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
