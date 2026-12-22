import type { BrainInfo, Section, UploadedFile } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useState } from "react";
import restingFace from "../../../assets/faces/resting/1.png";
import { BlockContext, Blocks, type BlockCtx } from "../blocks";
import { errorText, useHub } from "../lib/hub";
import { newClientId, shown } from "../lib/messages";
import { readDraft, writeDraft } from "../lib/theme";
import { useToast } from "../lib/toast";
import { Intake } from "./attach/Intake";
import { useAttachments } from "./attach/useAttachments";
import { AskBanner } from "./chat/AskBanner";
import { PendingRow } from "./chat/PendingRow";
import { Rows } from "./chat/Rows";
import { SectionHead } from "./chat/SectionHead";
import { SpokenRow } from "./chat/SpokenRow";
import { SOURCE, useConversation } from "./chat/useConversation";
import { usePanel } from "./chat/usePanel";
import { useStream } from "./chat/useStream";
import { Working } from "./chat/Working";
import { Composer } from "./Composer";
import type { Turn } from "./turns";

/** One room: its conversation, the composer and its panel. Shell keys it by room, so it starts fresh in each. */
export function SectionView({
  section,
  turn,
  sections,
  go,
  brain,
  canAttach,
  onOpenApprovals,
}: {
  section: Section;
  turn: Turn | undefined;
  sections: Section[];
  go: (sectionId: string) => void;
  brain?: BrainInfo | null;
  canAttach: boolean;
  onOpenApprovals?: () => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const id = section.id;
  const chat = useConversation(id);
  const { messages, loaded, more, older, asks, waiting, saying, loadOlder, refresh, drop } = chat;
  const { add: attach } = useAttachments(id);
  const { panel, put: putPanel, shown: hasPanel } = usePanel(section);
  const [showPanel, setShowPanel] = useState(false);
  const [draft, setDraft] = useState(() => readDraft(id));
  const [focusKey, setFocusKey] = useState(0);
  const { stream, inner, onScroll, follow, hold } = useStream([messages, chat.pending, chat.spoken, turn, loaded], () => loadOlder(hold));

  useEffect(() => {
    writeDraft(id, draft);
  }, [id, draft]);

  const sendLine = chat.send;
  const send = useCallback(
    (text: string, clientId?: string, attachments?: UploadedFile[]) => {
      follow();
      return sendLine(text, clientId, attachments);
    },
    [follow, sendLine],
  );

  const stop = useCallback(() => {
    hub.stopTurn(id).then(
      (stopped) => !stopped && toast("Nothing was running here"),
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
        if (now) send(text);
        else {
          setDraft(text);
          setFocusKey((k) => k + 1);
        }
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
    [hub, id, toast, send, sections, go, refresh, follow, putPanel],
  );

  const visible = shown(messages);

  return (
    <BlockContext.Provider value={ctx}>
      <div className={`sectionview ${hasPanel ? "has-panel" : ""} ${hasPanel && showPanel ? "panel-open" : ""}`} style={{ "--section": section.accent } as React.CSSProperties}>
        <SectionHead section={section} turn={turn} onStop={stop} hasPanel={hasPanel} showPanel={showPanel} onPanel={() => setShowPanel((s) => !s)} />
        <div className="sectionbody">
          <div className="chatcol">
            {canAttach ? <Intake onFiles={attach} /> : null}
            <AskBanner asks={asks} onReview={onOpenApprovals} />
            <div className="stream" ref={stream} onScroll={onScroll}>
              <div className="streaminner" ref={inner}>
                {loaded && !more ? <div className="streamstart">The start of {section.name}</div> : null}
                {older ? <div className="streamstart">Reading older messages</div> : null}
                <Rows messages={visible} />
                {waiting.map((p) => (
                  <PendingRow key={p.clientId} line={p} onRetry={() => send(p.text, p.clientId, p.attachments)} onDrop={() => drop(p.clientId)} />
                ))}
                {saying.map((s) => (
                  <SpokenRow key={s.clientId} line={s} />
                ))}
                {turn ? <Working turn={turn} onStop={stop} /> : null}
                {loaded && !visible.length && !waiting.length && !saying.length && !turn ? (
                  <div className="emptystate">
                    <span className="face" style={{ maskImage: `url("${restingFace}")` }} />
                    <h2>How may I help, sir?</h2>
                  </div>
                ) : null}
              </div>
            </div>
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={(text, attachments) => {
                setDraft("");
                send(text, newClientId(), attachments);
              }}
              running={!!turn}
              onStop={stop}
              placeholder={id === "diablo" ? "Talk to Diablo" : `Talk about ${section.name}`}
              focusKey={focusKey}
              sectionKey={id}
              brain={brain}
              canAttach={canAttach}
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
