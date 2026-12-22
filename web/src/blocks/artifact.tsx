import { ARTIFACT_WORDS as W } from "../lib/artifactWords";
import { useFileUrl } from "../lib/fileUrl";
import { str } from "../lib/format";
import { openArtifact, useOpenArtifact } from "../lib/openArtifact";
import { routeHash } from "../lib/route";
import { Icon } from "../ui/Icon";
import { Build } from "./cards";
import { arr, type BlockProps } from "./core";

export const KIND_ICONS: Record<string, string> = { html: "web", markdown: "page", svg: "picture", chart: "insights", table: "table", code: "code", image: "picture", video: "video" };

/** An artifact in a reply (hub/parts/artifacts/artifacts.py). A tap opens it beside the chat, as the version that reply made.
 * A block with no artifact behind it is a finished build. */
export function ArtifactBlock({ block }: BlockProps) {
  const open = useOpenArtifact();
  const id = str(block.artifact);
  if (!id) return <Build block={block} />;
  const n = typeof block.n === "number" ? block.n : null;
  if (str(block.type) === "video" && block.file) return <Shown block={block} />;
  const facts = [...arr<unknown>(block.facts).map(str), str(block.version)].filter(Boolean);
  return (
    <a
      className={`artcard ${open?.id === id ? "on" : ""}`}
      href={routeHash({ view: "artifact", id, ...(n ? { version: n } : {}) })}
      title={`${W.open} ${str(block.title)}`}
      onClick={(e) => {
        if (e.ctrlKey || e.metaKey || e.shiftKey) return;
        e.preventDefault();
        openArtifact(id, n);
      }}
    >
      <span className="articon">
        <Icon name={KIND_ICONS[str(block.type)] ?? "page"} size={20} />
      </span>
      <span className="artcardtext">
        <span className="artcardtitle">{str(block.title)}</span>
        <span className="artcardfacts">{facts.join(", ")}</span>
      </span>
      <Icon name="chevron" size={16} />
    </a>
  );
}

/** A picture or a video he made, in the reply. A tap on it opens it beside the chat with its versions. */
export function Shown({ block }: BlockProps) {
  const { url, failed } = useFileUrl(str(block.file) || null);
  const title = str(block.title);
  const open = () => openArtifact(str(block.artifact), typeof block.n === "number" ? block.n : null);
  return (
    <figure className="artshown">
      {!url ? (
        <div className="artwait" role="status">
          {failed ? W.file_failed : W.loading}
        </div>
      ) : str(block.type) === "video" ? (
        <video src={url} controls playsInline preload="metadata" aria-label={title} />
      ) : (
        <button type="button" aria-label={`${W.open} ${title}`} onClick={open}>
          <img src={url} alt={title} />
        </button>
      )}
      <figcaption>
        <button type="button" onClick={open}>
          {title}
        </button>
        <span>{str(block.version)}</span>
      </figcaption>
    </figure>
  );
}

/** Over a line of his that he wrote beside an artifact (docs/api.md, meta.about): which one, and the part he marked. */
export function AboutArtifact({ about }: { about: unknown }) {
  if (!about || typeof about !== "object") return null;
  const { id, title, selection } = about as Record<string, unknown>;
  if (typeof id !== "string") return null;
  return (
    <button type="button" className="artabout" onClick={() => openArtifact(id)}>
      <span>{`${W.about} ${str(title)}`}</span>
      {typeof selection === "string" ? <q>{selection}</q> : null}
    </button>
  );
}
