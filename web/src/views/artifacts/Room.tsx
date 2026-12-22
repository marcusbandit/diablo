import type { ArtifactListed } from "@diablo/hub";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { KIND_ICONS } from "../../blocks/artifact";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { ago, fullDate } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { openArtifact, useOpenArtifact } from "../../lib/openArtifact";
import { routeHash } from "../../lib/route";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";

const KINDS: Record<string, string> = {
  html: W.kind_html, markdown: W.kind_markdown, svg: W.kind_svg, chart: W.kind_chart, table: W.kind_table, code: W.kind_code,
};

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
            <span className="artcardfacts" title={fullDate(found.updated)}>{`${found.label}, ${ago(found.updated, now)}`}</span>
          </span>
        </span>
        <span className={`artsnippet ${found.kind === "code" ? "mono" : ""}`}>{found.snippet}</span>
      </a>
      <button type="button" className={`ghost arttool ${found.pinned ? "on" : ""}`} aria-label={`${mark} ${found.title}`} title={mark} onClick={onMark}>
        <Icon name={found.deleted ? "retry" : "pin"} size={16} />
      </button>
    </li>
  );
}

/** Everything Diablo made that is kept, with a search over the words in it. */
export function Room() {
  const { hub, link } = useHub();
  const toast = useToast();
  const open = useOpenArtifact();
  const [list, setList] = useState<ArtifactListed[] | null>(null);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [deleted, setDeleted] = useState(false);
  const asked = useRef(0);
  const term = query.trim();

  const load = useCallback(() => {
    const ask = ++asked.current;
    hub.artifacts({ q: term, deleted }).then(
      (found) => ask === asked.current && setList(found),
      (e) => {
        if (ask !== asked.current) return;
        setList((had) => had ?? []);
        toast(errorText(e), "fail");
      },
    );
  }, [hub, term, deleted, toast]);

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

  const kinds = useMemo(() => Object.keys(KINDS).filter((k) => k === kind || list?.some((a) => a.kind === k)), [list, kind]);
  const shown = (list ?? []).filter((a) => !kind || a.kind === kind);
  const pinned = deleted ? [] : shown.filter((a) => a.pinned);
  const rest = deleted ? shown : shown.filter((a) => !a.pinned);
  const now = Date.now() / 1000;

  const mark = async (found: ArtifactListed) => {
    try {
      await hub.changeArtifact(found.id, found.deleted ? { deleted: false } : { pinned: !found.pinned });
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
    <div className="page nod-page artroom">
      <header className="pagehead">
        <h1>{W.title}</h1>
        <div className="search-box">
          <Icon name="search" size={16} />
          <input className="input" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={W.search} aria-label={W.search} />
        </div>
      </header>
      <div className="artfilters">
        {kinds.length > 1 || kind ? (
          <div className="pill-tabs">
            {["", ...kinds].map((k) => (
              <button key={k} type="button" className={`pill-tab ${kind === k ? "on" : ""}`} aria-pressed={kind === k} onClick={() => setKind(k)}>
                {k ? KINDS[k] : W.kind_all}
              </button>
            ))}
          </div>
        ) : (
          <span />
        )}
        <button type="button" className={`button small ${deleted ? "on" : ""}`} aria-pressed={deleted} onClick={() => setDeleted((d) => !d)}>
          <Icon name="trash" size={15} />
          {W.show_deleted}
        </button>
      </div>
      {list === null ? null : !shown.length ? (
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
        </>
      )}
    </div>
  );
}
