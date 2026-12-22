import type { Artifact } from "@diablo/hub";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { PAGE_SANDBOX, pageDoc, readFrame, readsAhead, STILL_SANDBOX, stillDoc, type FrameNews } from "../../lib/sandbox";
import { fill } from "../../lib/words";
import { CodeBlock, Markdown } from "../../ui/Markdown";
import { Icon } from "../../ui/Icon";
import { Chart } from "./Chart";
import { csvRows, numberColumns, readChart, sortRows } from "./content";

const ROWS = 300;
/** A page can call out without end. Past this many times nobody is reading. */
const NEWS = 50;
const MARKS = 1000;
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
  const doc = useMemo(() => {
    const style = getComputedStyle(document.documentElement);
    return still ? stillDoc(DRAWING + content, style) : pageDoc(content, style, readsAhead(navigator.userAgent));
    // The colours of the theme are written into the page, so it starts again with new ones.
  }, [content, still, theme]);
  useEffect(() => {
    const left = { mark: MARKS, error: NEWS, link: NEWS };
    const on = (event: MessageEvent) => {
      const news = readFrame(event, frame.current?.contentWindow);
      if (!news || left[news.kind]-- <= 0) return;
      onNews(news);
    };
    window.addEventListener("message", on);
    return () => window.removeEventListener("message", on);
  }, [doc, onNews]);
  return <iframe key={theme} ref={frame} className="artframe" sandbox={still ? STILL_SANDBOX : PAGE_SANDBOX} referrerPolicy="no-referrer" srcDoc={doc} title={title} />;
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

export const LANGS: Record<string, string> = { html: "html", markdown: "markdown", svg: "svg", chart: "json", table: "csv" };

/** Whether there is something to see besides the source. */
export const drawable = (kind: string) => kind in LANGS;

export function Body({ found, source, onNews }: { found: Artifact; source: boolean; onNews: (news: FrameNews) => void }) {
  const { kind, content, title } = found;
  if (source || kind === "code") return <div className="artcode"><CodeBlock code={content} lang={LANGS[kind] ?? found.lang} /></div>;
  if (kind === "html" || kind === "svg") return <Frame key={found.shown} content={content} title={title} still={kind === "svg"} onNews={onNews} />;
  if (kind === "markdown") return <div className="artdoc"><Markdown source={content} /></div>;
  if (kind === "table") return <Sheet content={content} />;
  if (kind === "chart") return <Drawn content={content} />;
  return <div className="artnote">{W.unknown}</div>;
}
