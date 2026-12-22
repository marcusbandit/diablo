import type { GroupRoom } from "@diablo/hub";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { BlockContext, type BlockCtx } from "../../blocks";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { newClientId } from "../../lib/messages";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Line } from "./Line";
import { Members } from "./Members";
import { filled, WORDS as W } from "./words";
import { Write } from "./Write";

const TONES = ["var(--listening)", "var(--ok)", "var(--thinking)", "var(--chart-ink)", "var(--chart-warn)", "var(--chart-ok)"];
const NEAR = 80;

/** The room where he writes with several assistants at once. */
export function Group() {
  const { hub, link } = useHub();
  const toast = useToast();
  const [room, setRoom] = useState<GroupRoom | null>(null);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState("");
  const [focus, setFocus] = useState(0);
  const [leaving, setLeaving] = useState("");
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const asked = useRef(0);

  const change = useCallback(async (work: () => Promise<GroupRoom>) => {
    const mine = ++asked.current;
    const found = await work();
    if (mine === asked.current) setRoom(found);
  }, []);
  const reload = useCallback(async () => {
    try {
      await change(() => hub.group());
      setError("");
    } catch (e) {
      setError(errorText(e));
    }
  }, [hub, change]);
  const act = useCallback(
    async (work: () => Promise<GroupRoom>) => {
      try {
        await change(work);
        return true;
      } catch (e) {
        toast(errorText(e), "fail");
        return false;
      }
    },
    [change, toast],
  );
  useEffect(() => {
    if (link === "live" || !asked.current) void reload();
  }, [link, reload]);
  useHubEvents((e) => {
    if (e.kind === "group") void reload();
  });

  const write = useCallback((text: string) => {
    setDraft(text);
    setFocus((n) => n + 1);
  }, []);
  const unsent = useRef<{ text: string; id: string } | null>(null);
  const send = useCallback(
    async (text: string) => {
      setLeaving(text);
      setDraft("");
      const id = unsent.current?.text === text ? unsent.current.id : newClientId();
      unsent.current = (await act(() => hub.sayInGroup(text, "web", id))) ? null : { text, id };
      if (unsent.current) setDraft((now) => now || text);
      setLeaving("");
    },
    [act, hub],
  );

  const stream = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  useLayoutEffect(() => {
    const el = stream.current;
    if (el && (atEnd.current || leaving)) el.scrollTop = el.scrollHeight;
  }, [room, leaving]);

  const ctx = useMemo<BlockCtx>(
    () => ({
      hub,
      section: "diablo",
      act: async (body) => {
        try {
          const out = await hub.act(body, "diablo");
          if (out.message !== "done") toast(out.message);
          return true;
        } catch (e) {
          toast(errorText(e), "fail");
          return false;
        }
      },
      say: (text, now) => (now ? void send(text) : write(text)),
      open: () => {},
      answer: async (id, answer) => {
        try {
          await hub.answerQuestion(id, answer);
          await reload();
          return true;
        } catch (e) {
          toast(errorText(e), "fail");
          return false;
        }
      },
    }),
    [hub, toast, send, write, reload],
  );

  const added = useMemo(() => [...new Set([...(room?.members ?? []), ...(room?.lines ?? []).map((line) => ({ id: line.who }))].map((each) => each.id))].filter((id) => id.startsWith("a-")).sort(), [room]);
  const tone = (id: string) => (id === "milim" ? "var(--milim)" : id === "diablo" || id === "him" ? "var(--diablo)" : TONES[added.indexOf(id) % TONES.length]);

  if (!room) return <div className="page nod-page">{error ? <div className="plan-trouble" role="alert">{error}</div> : <div className="empty-card">{W.loading}</div>}</div>;
  const { writing } = room;
  const empty = !room.lines.length && !leaving;
  return (
    <BlockContext.Provider value={ctx}>
      <div className="group">
        <header className="group-head">
          <h1>{W.title}</h1>
          <div className="group-who">
            {room.members.map((each) => (
              <button key={each.id} type="button" className="chip" style={{ "--who": tone(each.id) } as CSSProperties} onClick={() => write(`${each.name}, ${draft}`)} title={filled(W.write_to, each.name)}>
                <i aria-hidden />
                {each.name}
              </button>
            ))}
            <button type="button" className="icon-btn" onClick={() => setOpen(true)} title={W.members} aria-label={W.members}>
              <Icon name="group" size={18} />
            </button>
            {room.lines.length && !sure ? (
              <button type="button" className="icon-btn" onClick={() => setSure(true)} title={W.clear} aria-label={W.clear}>
                <Icon name="trash" size={16} />
              </button>
            ) : null}
            {sure ? (
              <>
                <button type="button" className="button small danger" onClick={() => void act(() => hub.clearGroup()).then(() => setSure(false))}>
                  {W.clear}
                </button>
                <button type="button" className="button small" autoFocus onClick={() => setSure(false)}>
                  {W.keep}
                </button>
              </>
            ) : null}
          </div>
        </header>
        {error ? (
          <div className="plan-trouble" role="alert">
            {error}
          </div>
        ) : null}
        <div
          className="stream"
          ref={stream}
          onScroll={(e) => {
            const el = e.currentTarget;
            atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR;
          }}
        >
          <div className="streaminner">
            {empty ? (
              <div className="emptystate group-empty">
                <Icon name="group" size={44} />
                <h2>{W.empty}</h2>
                <div className="chips">
                  {W.tries.map((text) => (
                    <button key={text} type="button" className="chip" onClick={() => write(text)}>
                      {text}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            {room.lines.map((line) => (
              <Line key={line.id} line={line} tone={line.who === "diablo" || line.who === "him" ? undefined : tone(line.who)} />
            ))}
            {leaving ? (
              <article className="msg user pending">
                <div className="gutter">
                  <span className="who">{W.you}</span>
                </div>
                <div className="msgbody">
                  <div className="you">{leaving}</div>
                </div>
              </article>
            ) : null}
            {writing ? (
              <div className="group-writing" role="status" style={{ "--who": tone(writing.id) } as CSSProperties}>
                <i aria-hidden />
                <b>{writing.name}</b>
                <span>{writing.words || "thinking"}</span>
              </div>
            ) : null}
          </div>
        </div>
        <Write value={draft} focus={focus} running={writing !== null} sending={leaving !== ""} onChange={setDraft} onSend={() => void send(draft.trim())} onStop={() => void act(() => hub.stopGroup())} />
      </div>
      {open ? <Members room={room} tone={tone} onRoom={change} onClose={() => setOpen(false)} /> : null}
    </BlockContext.Provider>
  );
}
