import type { Block, HubEvent, Message, Pending as PendingAsk } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { asksIn } from "../../lib/asks";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { clientIdOf, hearWords, mergeMessages, newClientId, patchQuestion, type Spoken } from "../../lib/messages";
import { offerArtifact } from "../../lib/openArtifact";
import { useToast } from "../../lib/toast";
import type { Pending } from "./PendingRow";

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
  const [pending, setPending] = useState<Pending[]>([]);
  const [spoken, setSpoken] = useState<Spoken[]>([]);
  const [asks, setAsks] = useState<PendingAsk[]>([]);
  const current = useRef(id);
  const lastId = useRef(0);
  current.current = id;
  lastId.current = messages.length ? messages[messages.length - 1].id : 0;

  useEffect(() => {
    setMessages([]);
    setPending([]);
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
      },
      (e) => {
        setLoaded(true);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, id, toast]);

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
      if (after) offerArtifact(fresh);
      const sent = new Set(fresh.map(clientIdOf).filter(Boolean));
      setPending((p) => p.filter((x) => !sent.has(x.clientId)));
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

  const send = useCallback(
    async (text: string, clientId = newClientId(), attachments?: string[]) => {
      const body = text.trim();
      if (!body) return;
      setPending((p) => [...p.filter((x) => x.clientId !== clientId), { clientId, text: body, ts: Date.now() / 1000, state: "sending", attachments }]);
      try {
        await hub.chat(id, body, clientId, SOURCE, attachments?.length ? { attachments } : {});
        await refresh();
        setPending((p) => p.filter((x) => x.clientId !== clientId));
      } catch (e) {
        setPending((p) => p.map((x) => (x.clientId === clientId ? { ...x, state: "failed", error: errorText(e) } : x)));
      }
    },
    [hub, id, refresh],
  );

  const drop = useCallback((clientId: string) => setPending((all) => all.filter((x) => x.clientId !== clientId)), []);

  const sent = new Set(messages.map(clientIdOf).filter(Boolean));
  return {
    messages,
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
    drop,
  };
}
