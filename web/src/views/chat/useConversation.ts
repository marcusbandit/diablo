import type { Block, HubEvent, Message, Pending as PendingAsk } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { asksIn } from "../../lib/asks";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { clientIdOf, hearWords, mergeMessages, newClientId, patchQuestion, type Spoken } from "../../lib/messages";
import { offerArtifact } from "../../lib/openArtifact";
import { readOutbox, stillOpen, writeOutbox, type Outgoing } from "../../lib/outbox";
import { useToast } from "../../lib/toast";
import { replaces, standing, unread, unreadAgain, withAgain } from "../../lib/versions";

const PAGE = 60;
const OLDER = 40;
const AROUND = 30;
export const SOURCE = "web";

/** One room's conversation: its messages, the lines on their way out and what waits for his answer. */
export function useConversation(id: string, at?: number) {
  const { hub, link } = useHub();
  const toast = useToast();
  const [messages, setMessages] = useState<Message[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [more, setMore] = useState(false);
  const [older, setOlder] = useState(false);
  /** Newer messages exist that are not on the page: he jumped back to an old one. */
  const [newer, setNewer] = useState(false);
  const [pending, setPending] = useState<Outgoing[]>(() => readOutbox(id));
  const [again, setAgain] = useState<number | null>(null);
  const [old, setOld] = useState<Message[]>([]);
  const [beyond, setBeyond] = useState<Message[]>([]);
  const [spoken, setSpoken] = useState<Spoken[]>([]);
  const [asks, setAsks] = useState<PendingAsk[]>([]);
  const current = useRef(id);
  const lastId = useRef(0);
  const flying = useRef(new Set<string>());
  const start = useRef(at);
  const behind = useRef(false);
  /** Which read of a page may still land, and which window of the conversation is on the page. An
   * answer to a question about an earlier window would leave a gap, so it is dropped. */
  const reading = useRef(0);
  const shown = useRef(0);
  const [landed, setLanded] = useState(0);
  const paging = useRef(false);
  behind.current = newer;
  const now = useRef({ messages, pending });
  now.current = { messages, pending };
  current.current = id;
  lastId.current = messages.length ? messages[messages.length - 1].id : 0;

  /** Reads the newest page, or the one around a message, in place of what is there. */
  const open = useCallback(
    async (around?: number) => {
      const mine = ++reading.current;
      const back = around ? AROUND : PAGE;
      try {
        const [page, after] = await Promise.all([
          hub.messages(id, { limit: back, ...(around ? { before: around + 1 } : {}) }),
          around ? hub.messages(id, { after: around, limit: AROUND }) : [],
        ]);
        if (current.current !== id || mine !== reading.current) return;
        shown.current++;
        const last = after.length < AROUND;
        setMessages([...page, ...after]);
        setMore(page.length >= back);
        setNewer(!last);
        if (last) {
          setPending((p) => stillOpen(p, [...page, ...after], flying.current));
          setLanded((n) => n + 1);
        }
      } catch (e) {
        toast(errorText(e), "fail");
      }
      if (current.current === id) setLoaded(true);
    },
    [hub, id, toast],
  );

  /** A page still being read around another message no longer replaces this one. */
  const cancelOpen = useCallback(() => void reading.current++, []);

  useEffect(() => {
    setMessages([]);
    setOld([]);
    setBeyond([]);
    setAgain(null);
    setSpoken([]);
    setAsks([]);
    setLoaded(false);
    setMore(false);
    open(start.current);
  }, [open]);

  useEffect(() => writeOutbox(id, pending), [id, pending]);

  // Earlier versions of what is on screen, when they are older than the page that was read. They
  // stay apart from the messages, which must have no gap for paging back to work.
  const asked = useRef(new Set<number>());
  useEffect(() => {
    const byId = new Map([...old, ...messages].map((m) => [m.id, m]));
    for (const first of unread(standing(messages), byId)) {
      if (asked.current.has(first)) continue;
      asked.current.add(first);
      hub.messages(id, { after: first - 1, limit: OLDER }).then(
        (rows) => current.current === id && setOld((have) => mergeMessages(have, rows)),
        () => asked.current.delete(first),
      );
    }
  }, [hub, id, messages, old]);

  // Back at an old message, an answer given again belongs on the page though it was stored after its end.
  // It stays apart too, since the page is read on from its last message.
  const page = useMemo(() => (newer ? withAgain(messages, beyond) : messages), [newer, messages, beyond]);
  const sought = useRef(new Set<number>());
  useEffect(() => {
    if (!newer) return;
    for (const by of unreadAgain(page)) {
      if (sought.current.has(by)) continue;
      sought.current.add(by);
      hub.messages(id, { after: by - 1, limit: 1 }).then(
        (rows) => current.current === id && setBeyond((have) => mergeMessages(have, rows)),
        () => sought.current.delete(by),
      );
    }
  }, [hub, id, newer, page]);

  const loadAsks = useCallback(() => {
    hub.questions().then((list) => current.current === id && setAsks(asksIn(list, id)), () => {});
  }, [hub, id]);
  useEffect(loadAsks, [loadAsks]);

  const refresh = useCallback(async () => {
    if (behind.current) return;
    const after = lastId.current;
    const window = shown.current;
    try {
      const fresh = await hub.messages(id, after ? { after } : { limit: PAGE });
      if (current.current !== id || window !== shown.current || !fresh.length) return;
      setMessages((have) => mergeMessages(have, fresh));
      if (after) offerArtifact(fresh);
      const sent = new Set(fresh.map(clientIdOf).filter(Boolean));
      setSpoken((s) => s.filter((x) => !sent.has(x.clientId)));
    } catch {
      // the event stream brings it on the next change
    }
  }, [hub, id]);

  /** Asks the hub what became of the lines still open. It takes a line out again when its turn crashes, and
   * may have answered one whose request was cut off. */
  const settle = useCallback(async () => {
    const open = new Set(now.current.pending.map((x) => x.clientId));
    if (!open.size) return;
    if (behind.current) {
      // Back at an old message only the lines are settled; the page keeps its window.
      const rows = await hub.messages(id, { limit: PAGE });
      if (current.current === id) setPending((p) => stillOpen(p, rows, flying.current));
      return;
    }
    const window = shown.current;
    const mine = now.current.messages.filter((m) => m.role === "user" && open.has(clientIdOf(m) ?? ""));
    const from = Math.min(lastId.current + 1, ...mine.map((m) => m.id));
    const rows = await hub.messages(id, { after: from - 1, limit: 200 });
    if (current.current !== id) return;
    if (window !== shown.current) return setPending((p) => stillOpen(p, rows, flying.current));
    const kept = new Set(rows.map((m) => m.id));
    const gone = new Set(mine.filter((m) => !kept.has(m.id)).map((m) => m.id));
    setMessages((have) => mergeMessages(have.filter((m) => !gone.has(m.id)), rows));
    setPending((p) => stillOpen(p, rows, flying.current));
  }, [hub, id]);
  const settleSoon = useCallback(() => {
    refresh().then(settle).catch(() => {});
  }, [refresh, settle]);
  // The page reached the end again: what came in while it was read was passed over until now.
  useEffect(() => {
    if (landed) settleSoon();
  }, [landed, settleSoon]);

  const wasLive = useRef(link === "live");
  useEffect(() => {
    if (link === "live" && !wasLive.current) settleSoon();
    wasLive.current = link === "live";
    if (link !== "live") setSpoken([]);
  }, [link, settleSoon]);

  useEffect(() => {
    if (!spoken.length) return;
    const next = Math.min(...spoken.map((s) => s.until));
    const timer = setTimeout(() => setSpoken((all) => all.filter((s) => s.until > Date.now())), Math.max(0, next - Date.now()) + 20);
    return () => clearTimeout(timer);
  }, [spoken]);

  useHubEvents((e: HubEvent) => {
    // A question gets its section only when the reply that asked it is stored, with no question
    // event of its own, so this section's asks are read again with its messages.
    if (e.kind === "live_words") setSpoken((have) => hearWords(have, e, id));
    else if (e.kind === "message" && e.section === id) {
      refresh();
      loadAsks();
    } else if (e.kind === "turn" && e.section === id && (e.state === "done" || e.state === "failed")) {
      settleSoon();
      loadAsks();
    } else if (e.kind === "question" && e.question && typeof e.question === "object") {
      const question = e.question as Block;
      const mid = typeof e.message === "number" ? e.message : undefined;
      setMessages((have) => patchQuestion(have, mid, question));
      loadAsks();
    }
  });

  /** Reads one page back. `before` runs right before the older messages go in. */
  const loadOlder = useCallback(
    async (before: () => void) => {
      if (older || !more || !messages.length) return;
      setOlder(true);
      const window = shown.current;
      try {
        const page = await hub.messages(id, { before: messages[0].id, limit: OLDER });
        if (current.current !== id || window !== shown.current) return;
        before();
        setMessages((have) => mergeMessages(page, have));
        setMore(page.length >= OLDER);
      } catch (e) {
        toast(errorText(e), "fail");
      } finally {
        setOlder(false);
      }
    },
    [hub, id, messages, more, older, toast],
  );

  /** Reads one page on, while he is back at an old message. */
  const loadNewer = useCallback(async () => {
    const window = shown.current;
    if (!behind.current || paging.current) return;
    paging.current = true;
    try {
      const page = await hub.messages(id, { after: lastId.current, limit: OLDER });
      if (current.current !== id || window !== shown.current) return;
      setMessages((have) => mergeMessages(have, page));
      if (page.length >= OLDER) return;
      setNewer(false);
      setLanded((n) => n + 1);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      paging.current = false;
    }
  }, [hub, id, toast]);

  const send = useCallback(
    async (line: Pick<Outgoing, "text"> & Partial<Outgoing>) => {
      const text = line.text.trim();
      if (!text) return;
      const { clientId = newClientId(), attachments, files, edits, replyTo } = line;
      const out: Outgoing = { clientId, text, ts: Date.now() / 1000, state: "sending", attachments, files, edits, replyTo };
      const others = (p: Outgoing[]) => p.filter((x) => x.clientId !== clientId);
      setPending((p) => [...others(p), out]);
      flying.current.add(clientId);
      if (behind.current) await open();
      try {
        await hub.chat(id, text, clientId, SOURCE, {
          ...(attachments?.length ? { attachments } : {}),
          ...(edits != null ? { edits } : {}),
          ...(replyTo != null ? { reply_to: replyTo } : {}),
        });
        await refresh();
        setPending(others);
      } catch (e) {
        // The turn crashed, or only the connection did and he is still at it: the hub knows which.
        flying.current.delete(clientId);
        setPending((p) => p.map((x) => (x.clientId === clientId ? { ...x, error: errorText(e) } : x)));
        await settle().catch(() => setPending((p) => p.map((x) => (x.clientId === clientId ? { ...x, state: "failed" } : x))));
      } finally {
        flying.current.delete(clientId);
      }
    },
    [hub, id, open, refresh, settle],
  );

  /** Asks the same thing again. The reply it replaces stays, as an earlier version. */
  const retry = useCallback(
    async (reply: Message) => {
      setAgain(reply.id);
      try {
        await hub.chat(id, "again", newClientId(), SOURCE, { regenerates: reply.id });
        await refresh();
        if (behind.current) {
          const rows = await hub.messages(id, { limit: PAGE });
          if (current.current === id) setBeyond((have) => mergeMessages(have, rows.filter((m) => replaces(m) === reply.id)));
        }
      } catch (e) {
        // His own Stop is no failure: the earlier reply just stays.
        if (!errorText(e).endsWith(": stopped")) toast(errorText(e), "fail");
      } finally {
        setAgain(null);
      }
    },
    [hub, id, refresh, toast],
  );

  const drop = useCallback((clientId: string) => setPending((all) => all.filter((x) => x.clientId !== clientId)), []);

  const waiting = useMemo(() => {
    const sent = new Set(messages.map(clientIdOf));
    return pending.filter((p) => !sent.has(p.clientId));
  }, [messages, pending]);
  const sent = new Set(messages.map(clientIdOf).filter(Boolean));
  const answered = useMemo(() => new Set(messages.filter((m) => m.role === "assistant").map(clientIdOf)), [messages]);
  return {
    messages: page,
    /** The same without the answers that came after its end, which are no sign of how far he has read. */
    stretch: messages,
    old,
    again,
    loaded,
    more,
    older,
    newer,
    asks,
    pending,
    spoken,
    waiting,
    answered,
    saying: spoken.filter((s) => !sent.has(s.clientId)),
    open,
    cancelOpen,
    loadOlder,
    loadNewer,
    refresh,
    send,
    retry,
    drop,
  };
}
