import type { Artifact } from "@diablo/hub";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type MouseEvent } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { useFileUrl } from "../../lib/fileUrl";
import { keepFocus, PAGE_SANDBOX, pageDoc, readFrame, readsAhead, STILL_SANDBOX, stillDoc, type FrameNews } from "../../lib/sandbox";
import { fill } from "../../lib/words";
import { CodeBlock, Markdown } from "../../ui/Markdown";
import { Icon } from "../../ui/Icon";
import { Chart } from "./Chart";
import { csvRows, headingNames, numberColumns, readChart, sortRows } from "./content";

const ROWS = 300;
/** A page can call out without end. Only its first error counts, and past this many nobody is reading. */
const HEARD: Record<FrameNews["kind"], number> = { error: 1, link: 50, mark: 1000, escape: 50 };
const DRAWING = "<style>html,body{height:100%}body{display:flex}svg{display:block;margin:auto;max-width:100%;max-height:100%}</style>";

function useThemeName(): string {
  return useSyncExternalStore(
    (changed) => {
      const watch = new MutationObserver(changed);
      watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
      return () => watch.disconnect();
    },
    () => document.documentElement.dataset.theme ?? "",
  );
}

/** A page of Diablo's making, in the sandbox (lib/sandbox.ts). Its drawings get the one with no scripts. */
function Frame({ content, title, still, onNews }: { content: string; title: string; still: boolean; onNews: (news: FrameNews) => void }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const theme = useThemeName();
  const quiet = still || !("trustedTypes" in window); // without it the sandbox has a hole (lib/sandbox.ts)
  const doc = useMemo(() => {
    const style = getComputedStyle(document.documentElement);
    return quiet ? stillDoc((still ? DRAWING : "") + content, style) : pageDoc(content, style, readsAhead(navigator.userAgent));
    // The colours of the theme are written into the page, so it starts again with new ones.
  }, [content, still, quiet, theme]);
  useEffect(() => {
    const left = { ...HEARD };
    const on = (event: MessageEvent) => {
      const news = readFrame(event, frame.current?.contentWindow);
      if (news && left[news.kind]-- > 0) onNews(news);
    };
    window.addEventListener("message", on);
    return () => window.removeEventListener("message", on);
  }, [doc, onNews]);
    useEffect(() => (frame.current ? keepFocus(frame.current) : undefined), [theme]);
  return <iframe key={theme} ref={frame} className="artframe" sandbox={quiet ? STILL_SANDBOX : PAGE_SANDBOX} referrerPolicy="no-referrer" srcDoc={doc} title={title} />;
}

function Sheet({ content }: { content: string }) {
  const [head, ...rows] = useMemo(() => csvRows(content), [content]);
  const [by, setBy] = useState<{ column: number; down: boolean } | null>(null);
  const [most, setMost] = useState(ROWS);
  const width = Math.max(head?.length ?? 0, ...rows.slice(0, ROWS).map((r) => r.length));
  const numbers = useMemo(() => numberColumns(rows, width), [content, width]);
  const sorted = useMemo(() => (by ? sortRows(rows, by.column, by.down) : rows), [content, by]);
  const columns = Array.from({ length: width }, (_, i) => i);
  return (
    <div className="sheet">
      <table>
        <thead>
          <tr>
            {columns.map((i) => (
              <th key={i} className={numbers[i] ? "number" : ""} aria-sort={by?.column === i ? (by.down ? "descending" : "ascending") : undefined}>
                <button type="button" onClick={() => setBy((b) => (b?.column !== i ? { column: i, down: false } : b.down ? null : { column: i, down: true }))}>
                  {head?.[i] ?? ""}
                  <span className={`sorted ${by?.column === i ? (by.down ? "down" : "up") : ""}`}>
                    <Icon name="chevron" size={12} />
                  </span>
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, most).map((row, r) => (
            <tr key={r}>
              {columns.map((i) => (
                <td key={i} className={numbers[i] ? "number" : ""}>
                  {row[i] ?? ""}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="sheetfoot">
        {sorted.length > most ? (
          <button type="button" className="button small" onClick={() => setMost((n) => n + ROWS * 3)}>
            {W.more_rows}
          </button>
        ) : null}
        <span>{rows.length === 1 ? W.row_one : fill(W.rows, { n: rows.length.toLocaleString("en") })}</span>
      </div>
    </div>
  );
}

function Drawn({ content }: { content: string }) {
  const spec = useMemo(() => readChart(content), [content]);
  return spec ? <div className="artpad"><Chart spec={spec} /></div> : <div className="artnote">{W.no_chart}</div>;
}

/** A document whose own links (a list of contents, a footnote) go to their place in it. */
function Document({ content }: { content: string }) {
  const box = useRef<HTMLDivElement>(null);
  const go = (e: MouseEvent) => {
    const href = (e.target as Element).closest("a")?.getAttribute("href");
    if (!href?.startsWith("#") || !box.current) return;
    e.preventDefault();
    let name = href.slice(1);
    try {
      name = decodeURIComponent(name);
    } catch {
      // then the name is what it says
    }
    const headings = [...box.current.querySelectorAll("h1,h2,h3,h4,h5,h6")];
    const at = headingNames(headings.map((h) => h.textContent ?? "")).indexOf(name.toLowerCase());
    (box.current.querySelector(`[id="${CSS.escape(name)}"]`) ?? headings[at])?.scrollIntoView({ block: "start" });
  };
  return (
    <div className="artdoc" ref={box} onClick={go}>
      <Markdown source={content} />
    </div>
  );
}

function Seen({ file, video, title }: { file: string; video: boolean; title: string }) {
  const { url, failed } = useFileUrl(file);
  if (!url) return <div className="artnote" role="status">{failed ? W.file_failed : W.loading}</div>;
  return <div className="artseen">{video ? <video src={url} controls playsInline aria-label={title} /> : <img src={url} alt={title} />}</div>;
}

export const LANGS: Record<string, string> = { html: "html", markdown: "markdown", svg: "svg", chart: "json", table: "csv" };

/** Whether there is something to see besides the source. */
export const drawable = (kind: string) => kind in LANGS;

export function Body({ found, source, onNews }: { found: Artifact; source: boolean; onNews: (news: FrameNews) => void }) {
  const { kind, content, title } = found;
  if (kind === "image" || kind === "video") return found.file ? <Seen file={found.file} video={kind === "video"} title={title} /> : <div className="artnote">{W.file_failed}</div>;
  if (source || kind === "code") return <div className="artcode"><CodeBlock code={content} lang={LANGS[kind] ?? found.lang} /></div>;
  if (kind === "html" || kind === "svg") return <Frame key={found.shown} content={content} title={title} still={kind === "svg"} onNews={onNews} />;
  if (kind === "markdown") return <Document content={content} />;
  if (kind === "table") return <Sheet content={content} />;
  if (kind === "chart") return <Drawn content={content} />;
  return <div className="artnote">{W.unknown}</div>;
}
