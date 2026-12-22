import type { BrainInfo, Message, Section } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import restingFace from "../../../assets/faces/resting/1.png";
import { Blocks, type BlockCtx } from "../blocks";
import { stopReading } from "../lib/aloud";
import { loadDraft, saveDraft, type Target } from "../lib/draft";
import { errorText, useHub } from "../lib/hub";
import { mergeMessages, newClientId } from "../lib/messages";
import type { Outgoing } from "../lib/outbox";
import { useToast } from "../lib/toast";
import { arrange, standing, type Picks } from "../lib/versions";
import { Icon } from "../ui/Icon";
import type { OnMessage } from "./chat/Actions";
import { Intake } from "./attach/Intake";
import { filesIn } from "./attach/Sent";
import { emptyTray, useAttachments } from "./attach/useAttachments";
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
import { FindBar } from "./find/FindBar";
import { useJump } from "./find/useJump";
import { useReading } from "./notify/reading";
import { closePanel, usePanel as useOpenPanel } from "./palette/store";
import { RoomContext, usePins } from "./pins/pins";
import { PinnedList } from "./pins/PinnedList";
import { runningIn, type Turn } from "./turns";

const editTray = (room: string, message: Message) => `${room}/${message.id}`;

/** One room: its conversation, the composer and its panel. Shell keys it by room, so it starts fresh in each. */
export function SectionView({
  section,
  route,
  mark,
  onRead,
  turns,
  sections,
  go,
  brain,
  canAttach,
  onOpenApprovals,
}: {
  section: Section;
  /** Where the address points; a new object on every visit. */
  route: { at?: number };
  /** The newest message he has read here, null until the hub has said. */
  mark: number | null;
  onRead: (id: number) => void;
  turns: Turn[];
  sections: Section[];
  go: (sectionId: string) => void;
  brain?: BrainInfo | null;
  canAttach: boolean;
  onOpenApprovals?: () => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const id = section.id;
  const chat = useConversation(id, route.at);
  const turn = runningIn(turns, id);
  const { messages, old, loaded, more, older, asks, again, waiting, saying, answered, loadOlder, refresh, retry, drop } = chat;
  const { panel, put: putPanel, shown: hasPanel } = usePanel(section);
  const [showPanel, setShowPanel] = useState(false);
  const [saved] = useState(() => loadDraft(id));
  const [draft, setDraft] = useState(saved.text);
  const [focusKey, setFocusKey] = useState(0);
  const [target, setTarget] = useState<Target | null>(saved.target);
  const [picks, setPicks] = useState<Picks>({});
  const kept = useRef(saved.aside);
  const edited = target?.kind === "edit" ? target.message : null;
  const files = useAttachments(edited ? editTray(id, edited) : id, edited ? filesIn(edited.meta).length : 0);
  const clearFiles = files.clear;
  const scroll = useStream([messages, chat.pending, chat.spoken, turns, loaded, again], () => loadOlder(hold), !chat.newer, chat.loadNewer);
  const { stream, inner, onScroll, follow, hold, away } = scroll;
  const { jump, latest: toLatest, find } = useJump(route, chat, scroll);
  const behind = useRef(chat.newer);
  behind.current = chat.newer;
  const { newFrom, clear } = useReading(stream, { messages: useMemo(() => standing(chat.stretch), [chat.stretch]), newer: chat.newer, mark, onRead });
  const opened = useOpenPanel();
  const pins = usePins(id);
  useEffect(
    () => () => {
      closePanel("find");
      closePanel("pins");
    },
    [],
  );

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
      clear();
      sendLine(line);
    },
    [follow, clear, sendLine],
  );

  const write = useCallback((text: string) => {
    setDraft(text);
    setFocusKey((k) => k + 1);
  }, []);

  /** Leaves the edit or the quote. What he had written before the edit comes back. */
  const clearTarget = useCallback(() => {
    if (target?.kind === "edit") {
      clearFiles();
      write(kept.current);
    }
    setTarget(null);
  }, [target, write, clearFiles]);

  const latest = useRef({ draft, target });
  latest.current = { draft, target };
  const on = useMemo<OnMessage>(
    () => ({
      edit: (message: Message) => {
        const before = latest.current.target;
        if (before?.kind !== "edit") kept.current = latest.current.draft;
        else if (before.message.id !== message.id) emptyTray(editTray(id, before.message));
        setTarget({ kind: "edit", message });
        write(message.text);
      },
      reply: (message: Message) => {
        const before = latest.current.target;
        const editing = before?.kind === "edit";
        if (editing) emptyTray(editTray(id, before.message));
        setTarget({ kind: "reply", message });
        write(editing ? kept.current : latest.current.draft);
      },
      retry: (message: Message) => {
        setPicks({});
        retry(message);
      },
      version: (root, version) => setPicks((p) => ({ ...p, [root]: version })),
    }),
    [id, retry, write],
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
        if (!behind.current) follow();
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
  const visible = useMemo(() => {
    const leaving = waiting.filter((p) => p.state === "sending" && p.edits != null).map((p) => p.edits as number);
    // Back at an old message the working card is not in sight, so the reply stays until the new one is there.
    return standing(messages, leaving).filter((m) => chat.newer || m.id !== again);
  }, [messages, waiting, again, chat.newer]);
  // A finished reply gives way to the stored one the moment that is on the page.
  const live = turns.filter((t) => t.section === id && !(t.clientId && answered.has(t.clientId)) && !(t.reply && messages.some((m) => m.id === t.reply)));
  // Back at an old message, the page does not reach the end, and what stands there waits too.
  const ending = chat.newer ? { waiting: [], saying: [], live: [] } : { waiting, saying, live };
  const busy = !!turn || again !== null || chat.pending.some((p) => p.state === "sending");
  const rows = useMemo(() => arrange(visible, old.length ? mergeMessages(old, messages) : messages, picks), [visible, old, messages, picks]);

  return (
    <RoomContext ctx={ctx} pins={pins}>
      <div className={`sectionview ${hasPanel ? "has-panel" : ""} ${hasPanel && showPanel ? "panel-open" : ""}`} style={{ "--section": section.accent } as React.CSSProperties}>
        <SectionHead section={section} turn={turn} hasPanel={hasPanel} showPanel={showPanel} onPanel={() => setShowPanel((s) => !s)} />
        <div className="sectionbody">
          <div className="chatcol">
            {canAttach ? <Intake onFiles={files.add} /> : null}
            <AskBanner asks={asks} onReview={onOpenApprovals} />
            <div className="streambox">
              {opened === "find" ? <FindBar room={id} onFound={find} /> : null}
              <div className="stream" ref={stream} onScroll={onScroll}>
                <div className="streaminner" ref={inner}>
                  {loaded && !more ? <div className="streamstart">The start of {section.name}</div> : null}
                  {older ? <div className="streamstart">Reading older messages</div> : null}
                  <Rows rows={rows} busy={busy} on={on} newFrom={newFrom} />
                  {ending.waiting.map((p) => (
                    <PendingRow key={p.clientId} line={p} onRetry={() => send(p)} onDrop={() => drop(p.clientId)} />
                  ))}
                  {ending.saying.map((s) => (
                    <SpokenRow key={s.clientId} line={s} />
                  ))}
                  {ending.live.map((t) => (
                    <Working key={t.id} turn={t} />
                  ))}
                  {loaded && !visible.length && !waiting.length && !saying.length && !live.length ? (
                    <div className="emptystate">
                      <span className="face" style={{ maskImage: `url("${restingFace}")` }} />
                      <h2>How may I help, sir?</h2>
                    </div>
                  ) : null}
                </div>
                {away || chat.newer ? (
                  <button type="button" className="tolatest" onClick={toLatest} title={WORDS.toLatest} aria-label={WORDS.toLatest}>
                    <Icon name="down" size={18} />
                  </button>
                ) : null}
              </div>
            </div>
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={(text, added) => {
                const all = [...(edited ? filesIn(edited.meta) : []), ...added];
                setDraft(edited ? kept.current : "");
                setTarget(null);
                send({
                  text,
                  attachments: all.length ? all.map((f) => f.id) : undefined,
                  files: all,
                  edits: edited?.id,
                  replyTo: target?.kind === "reply" ? target.message.id : undefined,
                });
              }}
              running={busy}
              onStop={stop}
              placeholder={id === "diablo" ? "Talk to Diablo" : `Talk about ${section.name}`}
              focusKey={focusKey}
              sectionKey={id}
              brain={brain}
              files={files}
              canAttach={canAttach}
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
      {opened === "pins" ? <PinnedList onOpen={jump} /> : null}
    </RoomContext>
  );
}
