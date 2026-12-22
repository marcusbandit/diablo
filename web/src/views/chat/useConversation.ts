import type { Block, HubEvent, Message, Pending as PendingAsk } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { asksIn } from "../../lib/asks";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { clientIdOf, hearWords, mergeMessages, newClientId, patchQuestion, shown, type Spoken } from "../../lib/messages";
import { readOutbox, writeOutbox, type Outgoing } from "../../lib/outbox";
import { useToast } from "../../lib/toast";
import { unread } from "../../lib/versions";

const PAGE = 60;
const OLDER = 40;
export const SOURCE = "web";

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
  const current = useRef(id);
  const lastId = useRef(0);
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
        const stored = new Set(page.map(clientIdOf));
        setPending((p) => p.filter((x) => !stored.has(x.clientId)));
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
    for (const first of unread(shown(messages), byId)) {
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

  const wasLive = useRef(link === "live");
  useEffect(() => {
    if (link === "live" && !wasLive.current) refresh();
    wasLive.current = link === "live";
    if (link !== "live") setSpoken([]);
  }, [link, refresh]);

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
      refresh();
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

  /** Rows whose superseded mark may have changed since they were read. */
  const reread = useCallback(
    async (from: number) => {
      const rows = await hub.messages(id, { after: from - 1, limit: 200 });
      if (current.current === id) setMessages((have) => mergeMessages(have, rows));
    },
    [hub, id],
  );

  const send = useCallback(
    async (line: Pick<Outgoing, "text"> & Partial<Outgoing>) => {
      const text = line.text.trim();
      if (!text) return;
      const { clientId = newClientId(), attachments, edits, replyTo } = line;
      const out: Outgoing = { clientId, text, ts: Date.now() / 1000, state: "sending", attachments, edits, replyTo };
      setPending((p) => [...p.filter((x) => x.clientId !== clientId), out]);
      try {
        await hub.chat(id, text, clientId, SOURCE, {
          ...(attachments?.length ? { attachments } : {}),
          ...(edits != null ? { edits } : {}),
          ...(replyTo != null ? { reply_to: replyTo } : {}),
        });
        await (edits != null ? reread(edits) : refresh()).catch(() => {});
        setPending((p) => p.filter((x) => x.clientId !== clientId));
      } catch (e) {
        // The hub takes a line it could not answer out of the history, so it stays here with Retry.
        setMessages((have) => have.filter((m) => clientIdOf(m) !== clientId));
        setPending((p) => [...p.filter((x) => x.clientId !== clientId), { ...out, state: "failed", error: errorText(e) }]);
      }
    },
    [hub, id, refresh, reread],
  );

  /** Asks the same thing again. The reply it replaces stays, as an earlier version. */
  const retry = useCallback(
    async (reply: Message) => {
      setAgain(reply.id);
      try {
        await hub.chat(id, "again", newClientId(), SOURCE, { regenerates: reply.id });
        await reread(reply.id).catch(() => {});
      } catch (e) {
        // His own Stop is no failure: the earlier reply just stays.
        if (!errorText(e).endsWith(": stopped")) toast(errorText(e), "fail");
      } finally {
        setAgain(null);
      }
    },
    [hub, id, reread, toast],
  );

  const drop = useCallback((clientId: string) => setPending((all) => all.filter((x) => x.clientId !== clientId)), []);

  const sent = new Set(messages.map(clientIdOf).filter(Boolean));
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
    waiting: pending.filter((p) => !sent.has(p.clientId)),
    saying: spoken.filter((s) => !sent.has(s.clientId)),
    loadOlder,
    refresh,
    send,
    retry,
    drop,
  };
}
