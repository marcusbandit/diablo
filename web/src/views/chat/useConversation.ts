import { HubError, type Hub, type Block, type HubEvent, type Message, type Pending as PendingAsk } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { asksIn } from "../../lib/asks";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { clientIdOf, hearWords, mergeMessages, newClientId, patchQuestion, type Spoken } from "../../lib/messages";
import { readOutbox, stillOpen, writeOutbox, type Outgoing } from "../../lib/outbox";
import { useToast } from "../../lib/toast";
import { standing, unread } from "../../lib/versions";
import { useQueue } from "./useQueue";

const PAGE = 60;
const OLDER = 40;
export const SOURCE = "web";
/** The hub answers a line itself but keeps no queue: the standby while the main one is away. */
const NO_QUEUE = [404, 405, 503];
/** How long a stored message may still be on its way out when the queue already has it again. */
const BACK_MS = 150;

/** Ends the reply he is writing, for such a hub: the line after it would wait for all of it. */
async function stopFirst(hub: Hub, section: string) {
  try {
    if (!(await hub.stopTurn(section))) return;
    for (let i = 0; i < 20 && (await hub.turns()).some((t) => t.section === section); i++) await new Promise((done) => setTimeout(done, 100));
  } catch {
    // The line still goes, after the reply.
  }
}

/** One room's conversation: its messages, the lines on their way out and what waits for his answer. */
export function useConversation(id: string) {
  const { hub, link } = useHub();
  const toast = useToast();
  const [messages, setMessages] = useState<Message[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [more, setMore] = useState(false);
  const [older, setOlder] = useState(false);
  const [pending, setPending] = useState<Outgoing[]>(() => readOutbox(id));
  const [again, setAgain] = useState<number | null>(null);
  const [old, setOld] = useState<Message[]>([]);
  const [spoken, setSpoken] = useState<Spoken[]>([]);
  const [asks, setAsks] = useState<PendingAsk[]>([]);
  const queue = useQueue(id);
  const { lines: queued, read: readQueue, setLines, news } = queue;
  const current = useRef(id);
  const lastId = useRef(0);
  const flying = useRef(new Set<string>());
  const now = useRef({ messages, pending, queued });
  now.current = { messages, pending, queued };
  current.current = id;
  lastId.current = messages.length ? messages[messages.length - 1].id : 0;

  useEffect(() => {
    setMessages([]);
    setOld([]);
    setAgain(null);
    setSpoken([]);
    setAsks([]);
    setLoaded(false);
    setMore(false);
    hub.messages(id, { limit: PAGE }).then(
      (page) => {
        if (current.current !== id) return;
        setMessages(page);
        setMore(page.length >= PAGE);
        setLoaded(true);
        settleSoon.current();
      },
      (e) => {
        setLoaded(true);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, id, toast]);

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

  const loadAsks = useCallback(() => {
    hub.questions().then((list) => current.current === id && setAsks(asksIn(list, id)), () => {});
  }, [hub, id]);
  useEffect(loadAsks, [loadAsks]);

  const refresh = useCallback(async () => {
    const after = lastId.current;
    try {
      const fresh = await hub.messages(id, after ? { after } : { limit: PAGE });
      if (current.current !== id || !fresh.length) return;
      setMessages((have) => mergeMessages(have, fresh));
      const sent = new Set(fresh.map(clientIdOf).filter(Boolean));
      setSpoken((s) => s.filter((x) => !sent.has(x.clientId)));
    } catch {
      // the event stream brings it on the next change
    }
  }, [hub, id]);

  /** Asks the hub what became of the lines still open. It may have one whose request was cut off, in its
   * queue or answered already, and it takes a line out of the history again when its turn crashes. */
  const settle = useCallback(async () => {
    const open = new Set([...now.current.pending.map((x) => x.clientId), ...now.current.queued.map((x) => x.client_id)]);
    if (!open.size) return;
    const mine = now.current.messages.filter((m) => m.role === "user" && open.has(clientIdOf(m) ?? ""));
    const from = Math.min(lastId.current + 1, ...mine.map((m) => m.id));
    const [rows, lines] = await Promise.all([hub.messages(id, { after: from - 1, limit: 200 }), readQueue().catch(() => [])]);
    if (current.current !== id) return;
    const kept = new Set(rows.map((m) => m.id));
    const gone = new Set(mine.filter((m) => !kept.has(m.id)).map((m) => m.id));
    setMessages((have) => mergeMessages(have.filter((m) => !gone.has(m.id)), rows));
    setPending((p) => stillOpen(p, rows, flying.current, new Set(lines.map((x) => x.client_id))));
  }, [hub, id, readQueue]);
  const settleSoon = useRef(() => {});
  settleSoon.current = () => void refresh().then(settle).catch(() => {});

  // A line the hub took out of the history and put back in its queue, such as one a reply could not take in.
  const back = queued.filter((x) => x.state !== "running" && messages.some((m) => m.role === "user" && clientIdOf(m) === x.client_id)).map((x) => x.client_id).join(" ");
  useEffect(() => {
    if (!back) return;
    const timer = setTimeout(() => settleSoon.current(), BACK_MS);
    return () => clearTimeout(timer);
  }, [back]);

  const wasLive = useRef(link === "live");
  useEffect(() => {
    if (link === "live" && !wasLive.current) settleSoon.current();
    wasLive.current = link === "live";
    if (link !== "live") setSpoken([]);
  }, [link]);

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
      settleSoon.current();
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
      try {
        const page = await hub.messages(id, { before: messages[0].id, limit: OLDER });
        if (current.current !== id) return;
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

  const send = useCallback(
    async (line: Pick<Outgoing, "text"> & Partial<Outgoing>) => {
      const text = line.text.trim();
      if (!text) return;
      const { clientId = newClientId(), attachments, files, edits, replyTo } = line;
      // An edit takes back everything after the line, so what he is answering now goes with it.
      const first = line.now || edits != null;
      const out: Outgoing = { clientId, text, ts: Date.now() / 1000, state: "sending", attachments, files, edits, replyTo, now: first };
      const extra = {
        ...(attachments?.length ? { attachments } : {}),
        ...(edits != null ? { edits } : {}),
        ...(replyTo != null ? { reply_to: replyTo } : {}),
      };
      const others = (p: Outgoing[]) => p.filter((x) => x.clientId !== clientId);
      setPending((p) => [...others(p), out]);
      flying.current.add(clientId);
      try {
        const before = news.current;
        try {
          const kept = await hub.sendQueued(id, text, clientId, SOURCE, { ...extra, ...(first ? { now: true } : {}) });
          if (current.current !== id) return;
          // The event with the new queue came first most times; this is for when it did not.
          if (kept && before === news.current) setLines((have) => [...have.filter((x) => x.client_id !== clientId), kept]);
          if (!kept) await refresh();
        } catch (e) {
          if (!(e instanceof HubError) || !NO_QUEUE.includes(e.status)) throw e;
          if (first) await stopFirst(hub, id);
          await hub.chat(id, text, clientId, SOURCE, extra);
          await refresh();
        }
        setPending(others);
      } catch (e) {
        // The hub refused it, or only the connection broke and the hub has it: it knows which.
        flying.current.delete(clientId);
        setPending((p) => p.map((x) => (x.clientId === clientId ? { ...x, error: errorText(e) } : x)));
        await settle().catch(() => setPending((p) => p.map((x) => (x.clientId === clientId ? { ...x, state: "failed" } : x))));
      } finally {
        flying.current.delete(clientId);
      }
    },
    [hub, id, news, refresh, setLines, settle],
  );

  /** Asks the same thing again. The reply it replaces stays, as an earlier version. */
  const retry = useCallback(
    async (reply: Message) => {
      setAgain(reply.id);
      try {
        await hub.chat(id, "again", newClientId(), SOURCE, { regenerates: reply.id });
        await refresh();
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
    const sent = new Set([...messages.map(clientIdOf), ...queued.map((x) => x.client_id)]);
    return pending.filter((p) => !sent.has(p.clientId));
  }, [messages, pending, queued]);
  const sent = new Set(messages.map(clientIdOf).filter(Boolean));
  const answered = useMemo(() => new Set(messages.filter((m) => m.role === "assistant").map(clientIdOf)), [messages]);
  return {
    messages,
    old,
    again,
    loaded,
    more,
    older,
    asks,
    pending,
    spoken,
    waiting,
    answered,
    saying: spoken.filter((s) => !sent.has(s.clientId)),
    loadOlder,
    refresh,
    send,
    retry,
    drop,
    queue,
  };
}
