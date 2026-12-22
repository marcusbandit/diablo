import type { ArtifactListed } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { KIND_ICONS } from "../../blocks/artifact";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { useFileUrl } from "../../lib/fileUrl";
import { ago, fullDate } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { openArtifact, useOpenArtifact } from "../../lib/openArtifact";
import { routeHash, type Route } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";

const KINDS: Record<string, string> = {
  html: W.kind_html, markdown: W.kind_markdown, svg: W.kind_svg, chart: W.kind_chart, table: W.kind_table, code: W.kind_code, image: W.kind_image, video: W.kind_video,
};

/** The picture itself, or how a video starts, fetched once its row comes near. */
function Thumb({ file, video }: { file: string; video: boolean }) {
  const box = useRef<HTMLSpanElement>(null);
  const [near, setNear] = useState(false);
  const { url } = useFileUrl(near ? file : null);
  useEffect(() => {
    if (near || !box.current) return;
    const watch = new IntersectionObserver((seen) => seen.some((s) => s.isIntersecting) && setNear(true), { rootMargin: "300px" });
    watch.observe(box.current);
    return () => watch.disconnect();
  }, [near]);
  return (
    <span className="artthumb" ref={box}>
      {!url ? null : video ? <video src={url} muted playsInline preload="metadata" tabIndex={-1} aria-hidden /> : <img src={url} alt="" />}
    </span>
  );
}

function Entry({ found, on, now, onMark }: { found: ArtifactListed; on: boolean; now: number; onMark: () => void }) {
  const mark = found.deleted ? W.bring_back : found.pinned ? W.unpin : W.pin;
  return (
    <li className={`artentry ${on ? "on" : ""}`}>
      <a
        href={routeHash({ view: "artifact", id: found.id })}
        onClick={(e) => {
          if (e.ctrlKey || e.metaKey || e.shiftKey) return;
          e.preventDefault();
          openArtifact(found.id);
        }}
      >
        <span className="artentryhead">
          <span className="articon">
            <Icon name={KIND_ICONS[found.kind] ?? "page"} size={18} />
          </span>
          <span className="artcardtext">
            <span className="artcardtitle">{found.title}</span>
            <span className="artcardfacts" title={fullDate(found.written)}>{`${found.label}, ${ago(found.written, now)}`}</span>
          </span>
        </span>
        {found.file ? <Thumb file={found.file} video={found.kind === "video"} /> : null}
        <span className={`artsnippet ${found.kind === "code" ? "mono" : ""}`}>{found.snippet}</span>
      </a>
      <button type="button" className={`ghost arttool ${found.pinned ? "on" : ""}`} aria-label={`${mark} ${found.title}`} title={mark} data-mark={found.id} onClick={onMark}>
        <Icon name={found.deleted ? "retry" : "pin"} size={16} />
      </button>
    </li>
  );
}

const PAGE = 60;
type Asked = { term: string; kind: string; deleted: boolean };

/** Everything Diablo made that is kept, with a search over the words in it. */
export function Room({ route }: { route: Extract<Route, { view: "artifacts" }> }) {
  const { hub, link } = useHub();
  const toast = useToast();
  const open = useOpenArtifact();
  const [query, setQuery] = useState(route.q ?? "");
  const [kind, setKind] = useState(route.kind ?? "");
  const [deleted, setDeleted] = useState(route.deleted ?? false);
  const [most, setMost] = useState(PAGE);
  /** The list with what it answers: an older one is never shown for a new question. */
  const [found, setFound] = useState<{ list: ArtifactListed[]; more: boolean; asked: Asked } | null>(null);
  const [failed, setFailed] = useState("");
  const [said, setSaid] = useState("");
  const asked = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const next = useRef<string[]>([]);
  const term = query.trim();

  // Each visit is a new route, also with the same words.
  useEffect(() => {
    setQuery(route.q ?? "");
    setKind(route.kind ?? "");
    setDeleted(route.deleted ?? false);
  }, [route]);
  useEffect(() => {
    window.history.replaceState(window.history.state, "", routeHash({ view: "artifacts", q: term, kind, deleted }));
    setMost(PAGE);
  }, [term, kind, deleted]);

  const load = useCallback(() => {
    const ask = ++asked.current;
    return hub.artifacts({ q: term, deleted, kind, limit: most }).then(
      (out) => {
        if (ask !== asked.current) return;
        setFound({ list: out.artifacts, more: out.more, asked: { term, kind, deleted } });
        setFailed("");
      },
      (e) => ask === asked.current && setFailed(errorText(e)),
    );
  }, [hub, term, deleted, kind, most]);

  useEffect(() => {
    const timer = setTimeout(load, term ? 250 : 0);
    return () => clearTimeout(timer);
  }, [load, term]);
  useHubEvents((e) => {
    if (e.kind === "artifact") load();
  });
  const live = useRef(link === "live");
  useEffect(() => {
    if (link === "live" && !live.current) load();
    live.current = link === "live";
  }, [link, load]);

  const same = found !== null && found.asked.deleted === deleted && found.asked.kind === kind;
  // While the next search is on its way the last one stays, unless that one failed.
  const list = found && same && (found.asked.term === term || !failed) ? found.list : null;
  const pinned = deleted ? [] : (list ?? []).filter((a) => a.pinned);
  const rest = deleted ? (list ?? []) : (list ?? []).filter((a) => !a.pinned);
  const now = Date.now() / 1000;

  // A pin moves its row to the other list, so the keys go to where it went, or to the row after one that left.
  useEffect(() => {
    if (!next.current.length) return;
    if (document.activeElement === document.body)
      for (const id of next.current) {
        const button = box.current?.querySelector<HTMLElement>(`[data-mark="${CSS.escape(id)}"]`);
        if (!button) continue;
        button.focus({ preventScroll: true });
        break;
      }
    next.current = [];
  }, [found]);

  const mark = async (one: ArtifactListed) => {
    const order = [...pinned, ...rest].map((a) => a.id);
    const at = order.indexOf(one.id);
    try {
      await hub.changeArtifact(one.id, one.deleted ? { deleted: false } : { pinned: !one.pinned });
      next.current = [one.id, order[at + 1], order[at - 1]].filter(Boolean);
      setSaid(`${one.deleted ? W.now_back : one.pinned ? W.now_unpinned : W.now_pinned}: ${one.title}`);
      load();
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };
  const entries = (some: ArtifactListed[]) => (
    <ul className="artgrid">
      {some.map((a) => (
        <Entry key={a.id} found={a} on={open?.id === a.id} now={now} onMark={() => mark(a)} />
      ))}
    </ul>
  );

  return (
    <div className="page nod-page artroom" ref={box}>
      <header className="pagehead">
        <h1>{W.title}</h1>
        <div className="search-box">
          <Icon name="search" size={16} />
          <input className="input" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={W.search} aria-label={W.search} />
        </div>
      </header>
      <div className="artfilters">
        <div className="pill-tabs">
          {["", ...Object.keys(KINDS)].map((k) => (
            <button key={k} type="button" className={`pill-tab ${kind === k ? "on" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)}>
              {k ? KINDS[k] : W.kind_all}
            </button>
          ))}
        </div>
        <button type="button" className={`button small ${deleted ? "on" : ""}`} aria-pressed={deleted} onClick={() => setDeleted((d) => !d)}>
          <Icon name="trash" size={15} />
          {W.show_deleted}
        </button>
      </div>
      <p className="artunseen" role="status">
        {said}
      </p>
      {list === null ? (
        failed ? (
          <div className="empty-card">
            <strong>{failed}</strong>
            <button type="button" className="button small" onClick={load}>
              {W.retry}
            </button>
          </div>
        ) : null
      ) : !list.length ? (
        <div className="empty-card">
          <strong>{term || kind ? W.none_found : deleted ? W.none_deleted : W.empty}</strong>
        </div>
      ) : (
        <>
          {pinned.length ? (
            <section className="artgroup">
              <h2>{W.pinned}</h2>
              {entries(pinned)}
            </section>
          ) : null}
          {rest.length ? (
            <section className="artgroup">
              {pinned.length ? <h2>{W.rest}</h2> : null}
              {entries(rest)}
            </section>
          ) : null}
          {found?.more ? (
            <button type="button" className="button small artmore" onClick={() => setMost((n) => n + PAGE * 2)}>
              {W.show_more}
            </button>
          ) : null}
        </>
      )}
    </div>
  );
}
