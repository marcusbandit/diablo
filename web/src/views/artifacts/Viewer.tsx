import type { Artifact, ArtifactHead } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { KIND_ICONS } from "../../blocks/artifact";
import { ARTIFACT_WORDS as W } from "../../lib/artifactWords";
import { copyText } from "../../lib/clipboard";
import { clock, day, fullDate, sameDay } from "../../lib/format";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { newClientId } from "../../lib/messages";
import { routeHash } from "../../lib/route";
import type { FrameNews } from "../../lib/sandbox";
import { useToast } from "../../lib/toast";
import { fill } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Markdown } from "../../ui/Markdown";
import { Ask, type Asked } from "./Ask";
import { Body, drawable } from "./Body";
import { fileOf } from "./content";

/** The artifact, kept up to date. `version` null follows its newest; a number stays on that one. */
function useArtifact(id: string, start: number | null, ask: unknown) {
  const { hub, link } = useHub();
  const [found, setFound] = useState<Artifact | null>(null);
  const [error, setError] = useState("");
  const wanted = useRef(start);
  const asked = useRef(0);
  const load = useCallback(
    async (version: number | null) => {
      wanted.current = version;
      const ask = ++asked.current;
      try {
        const next = await hub.artifact(id, version ?? undefined);
        if (ask !== asked.current) return;
        if (next.shown === next.version) wanted.current = null;
        setFound(next);
        setError("");
      } catch (e) {
        if (ask === asked.current) setError(errorText(e));
      }
    },
    [hub, id],
  );
  useEffect(() => {
    load(start);
  }, [load, start, ask]);
  useHubEvents((e) => {
    if (e.kind === "artifact" && e.id === id) load(wanted.current);
  });
  const live = useRef(link === "live");
  useEffect(() => {
    if (link === "live" && !live.current) load(wanted.current);
    live.current = link === "live";
  }, [link, load]);
  return { found, error, load };
}

function Tool({ icon, label, on, onClick }: { icon: string; label: string; on?: boolean; onClick: () => void }) {
  return (
    <button type="button" className={`ghost arttool ${on ? "on" : ""}`} aria-label={label} title={label} aria-pressed={on} onClick={onClick}>
      <Icon name={icon} size={17} />
    </button>
  );
}

/** A button and what it opens under it. A tap elsewhere or Escape closes it. */
function Drop({ label, face, className, children }: { label: string; face: ReactNode; className: string; children: (close: () => void) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const shut = () => {
    setOpen(false);
    box.current?.querySelector("button")?.focus();
  };
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const left = () => setOpen(false); // the focus went into the page's frame, which swallows the tap
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      shut();
    };
    window.addEventListener("pointerdown", away);
    window.addEventListener("blur", left);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", away);
      window.removeEventListener("blur", left);
      window.removeEventListener("keydown", key, true);
    };
  }, [open]);
  return (
    <div className="artdrop" ref={box}>
      <button type="button" className={className} aria-label={label} title={label} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {face}
      </button>
      {open ? <div className="artmenu">{children(shut)}</div> : null}
    </div>
  );
}

function when(ts: number): string {
  return sameDay(ts, Date.now() / 1000) ? clock(ts) : `${day(ts)}, ${clock(ts)}`;
}

function History({ found, onPick }: { found: Artifact; onPick: (version: number) => void }) {
  return (
    <ul className="artversions" aria-label={W.versions}>
      {found.versions.map((v) => {
        const note = v.restored ? fill(W.restored_from, { n: v.restored }) : v.note || (v.version === 1 ? W.first : "");
        return (
          <li key={v.version}>
            <button type="button" className={v.version === found.shown ? "on" : ""} aria-current={v.version === found.shown} title={fullDate(v.created)} onClick={() => onPick(v.version)}>
              <b>{`v${v.version}`}</b>
              <span>{note}</span>
              <time>{[v.by === "owner" ? W.by_you : "", when(v.created)].filter(Boolean).join(", ")}</time>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function Title({ found, naming, setNaming, onSave }: { found: Artifact; naming: boolean; setNaming: (on: boolean) => void; onSave: (title: string) => void }) {
  const done = useRef(false);
  if (!naming)
    return (
      <h2>
        <button type="button" title={found.title} aria-label={`${W.rename} ${found.title}`} onClick={() => setNaming(true)}>
          {found.title}
        </button>
      </h2>
    );
  const end = (title: string | null) => {
    if (done.current) return;
    done.current = true;
    setNaming(false);
    if (title && title.trim() && title.trim() !== found.title) onSave(title.trim());
  };
  return (
    <input
      className="artrename"
      aria-label={W.rename}
      defaultValue={found.title}
      maxLength={200}
      autoFocus
      onFocus={(e) => {
        done.current = false;
        e.target.select();
      }}
      onBlur={(e) => end(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter" && !e.nativeEvent.isComposing) end(e.currentTarget.value);
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          end(null);
        }
      }}
    />
  );
}

function save(found: Artifact) {
  const { name, type } = fileOf(found);
  const url = URL.createObjectURL(new Blob([found.content], { type: `${type};charset=utf-8` }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** One artifact with everything he can do to it. `alone` is a window that holds nothing else. */
export function Viewer({
  id,
  version,
  ask,
  section,
  alone = false,
  full = false,
  onFull,
  onClose,
}: {
  id: string;
  version: number | null;
  /** Changes when he opens the same one again. */
  ask?: unknown;
  /** The conversation his words about it go to. */
  section: string;
  alone?: boolean;
  full?: boolean;
  onFull?: () => void;
  onClose: () => void;
}) {
  const { hub } = useHub();
  const toast = useToast();
  const { found, error, load } = useArtifact(id, version, ask);
  const [source, setSource] = useState(false);
  const [naming, setNaming] = useState(false);
  const [link, setLink] = useState("");
  const [trouble, setTrouble] = useState<{ text: string; line: number } | null>(null);
  const [copied, setCopied] = useState(false);
  const [marked, setMarked] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState("");
  const shown = found?.shown;

  useEffect(() => {
    setLink("");
    setTrouble(null);
    setMarked("");
  }, [shown]);
  useEffect(() => {
    if (alone && found) document.title = found.title;
  }, [alone, found?.title]);

  // The first error is the one that broke the page; what follows is mostly its echo.
  const onNews = useCallback((news: FrameNews) => {
    if (news.kind === "link") setLink(news.url);
    else if (news.kind === "mark") setMarked(news.text);
    else setTrouble((had) => had ?? news);
  }, []);

  const change = async (work: () => Promise<ArtifactHead>, to: number | null = found && found.shown !== found.version ? found.shown : null) => {
    try {
      await work();
    } catch (e) {
      toast(errorText(e), "fail");
    }
    await load(to);
  };

  if (!found)
    return (
      <div className="artviewer">
        <header className="arthead">
          <h2 />
          <Tool icon="close" label={W.close} onClick={onClose} />
        </header>
        <div className="artnote" role="status">
          {error || W.loading}
          {error ? (
            <button type="button" className="button small" onClick={() => load(version)}>
              {W.retry}
            </button>
          ) : null}
        </div>
      </div>
    );

  const send = async (text: string, about: Asked = {}): Promise<boolean> => {
    setAsking(true);
    setAnswer("");
    try {
      const out = await hub.chat(section, text, newClientId(), "web", { artifact: { id, version: found.shown, ...about } });
      setMarked("");
      if (alone) setAnswer(out.reply);
      return true;
    } catch {
      toast(W.send_failed, "fail");
      return false;
    } finally {
      setAsking(false);
    }
  };

  const old = found.shown !== found.version;
  // What he marks in a document, a table or the source. A page in a frame tells its own (lib/sandbox.ts).
  const markHere = (e: { currentTarget: HTMLElement }) => {
    const box = e.currentTarget;
    setTimeout(() => {
      const now = window.getSelection();
      if (now && box.contains(now.anchorNode)) setMarked(now.toString().trim().slice(0, 2000));
    }, 0);
  };
  const copy = async () => {
    if (!(await copyText(found.content))) return toast(W.copy_failed, "fail");
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  };

  return (
    <div className="artviewer">
      <header className="arthead">
        <span className="artkind" title={found.label}>
          <Icon name={KIND_ICONS[found.kind] ?? "page"} size={17} />
        </span>
        <Title found={found} naming={naming} setNaming={setNaming} onSave={(title) => change(() => hub.changeArtifact(id, { title }))} />
        <Drop
          label={W.versions}
          className="artversion"
          face={
            <>
              {`v${found.shown}`}
              <Icon name="chevron" size={12} />
            </>
          }
        >
          {(close) => (
            <History
              found={found}
              onPick={(n) => {
                close();
                load(n === found.version ? null : n);
              }}
            />
          )}
        </Drop>
        <div className="arttools">
          {drawable(found.kind) ? <Tool icon={source ? "eye" : "code"} label={source ? W.preview : W.code} onClick={() => setSource((s) => !s)} /> : null}
          <Tool icon={copied ? "done" : "copy"} label={copied ? W.copied : W.copy} onClick={copy} />
          <Tool icon="download" label={W.download} onClick={() => save(found)} />
          {onFull ? <Tool icon="fit" label={full ? W.full_leave : W.full} on={full} onClick={onFull} /> : null}
          <Drop label={W.more} className="ghost arttool" face={<Icon name="more" size={17} />}>
            {(close) => {
              const item = (icon: string, label: string, run: () => void, danger = false) => (
                <button
                  type="button"
                  className={danger ? "danger" : ""}
                  onClick={() => {
                    close();
                    run();
                  }}
                >
                  <Icon name={icon} size={16} />
                  {label}
                </button>
              );
              return (
                <div className="artactions">
                  {alone ? null : item("open", W.own_window, () => window.open(`${window.location.pathname}${routeHash({ view: "artifact", id })}`, `artifact-${id}`, "popup,width=1100,height=800"))}
                  {item("pencil", W.rename, () => setNaming(true))}
                  {item("pin", found.pinned ? W.unpin : W.pin, () => change(() => hub.changeArtifact(id, { pinned: !found.pinned })))}
                  {found.deleted ? null : item("trash", W.remove, () => change(() => hub.changeArtifact(id, { deleted: true })), true)}
                </div>
              );
            }}
          </Drop>
          <Tool icon="close" label={W.close} onClick={onClose} />
        </div>
      </header>
      {found.deleted ? (
        <div className="artstrip">
          <span>{W.deleted}</span>
          <button type="button" className="button small" onClick={() => change(() => hub.changeArtifact(id, { deleted: false }))}>
            {W.bring_back}
          </button>
        </div>
      ) : old ? (
        <div className="artstrip">
          <button type="button" className="button small primary" onClick={() => change(() => hub.restoreArtifact(id, found.shown, found.version), null)}>
            {W.restore}
          </button>
          <button type="button" className="button small" onClick={() => load(null)}>
            {W.to_newest}
          </button>
        </div>
      ) : null}
      {link ? (
        <div className="artstrip">
          <span className="artaddress">
            {W.link} <b>{link}</b>
          </span>
          <a className="button small" href={link} target="_blank" rel="noopener noreferrer" onClick={() => setLink("")}>
            {W.open}
          </a>
          <Tool icon="close" label={W.dismiss} onClick={() => setLink("")} />
        </div>
      ) : null}
      {trouble && !source ? (
        <div className="artstrip fail" role="status">
          <span className="arterror">
            {trouble.line ? fill(W.error_line, { n: trouble.line }) : W.error} <b>{trouble.text}</b>
          </span>
          <button
            type="button"
            className="button small"
            disabled={asking}
            onClick={() => {
              const { text, line } = trouble;
              setTrouble(null);
              send(W.fix_request, { error: text, ...(line ? { line } : {}) }).then((sent) => !sent && setTrouble(trouble));
            }}
          >
            {W.fix}
          </button>
          <Tool icon="close" label={W.dismiss} onClick={() => setTrouble(null)} />
        </div>
      ) : null}
      <div className="artbody" onPointerUp={markHere} onKeyUp={markHere}>
        <Body found={found} source={source} onNews={onNews} />
      </div>
      {answer ? (
        <div className="artstrip">
          <div className="artanswer">
            <Markdown source={answer} />
          </div>
          <Tool icon="close" label={W.dismiss} onClick={() => setAnswer("")} />
        </div>
      ) : null}
      {old || found.deleted ? null : <Ask asking={asking} marked={marked} onForget={() => setMarked("")} onSend={(text) => send(text, marked ? { selection: marked } : {})} />}
    </div>
  );
}
