import { ARTIFACT_WORDS as W } from "../lib/artifactWords";
import { str } from "../lib/format";
import { openArtifact, useOpenArtifact } from "../lib/openArtifact";
import { routeHash } from "../lib/route";
import { Icon } from "../ui/Icon";
import { Build } from "./cards";
import { arr, type BlockProps } from "./core";

export const KIND_ICONS: Record<string, string> = { html: "web", markdown: "page", svg: "picture", chart: "insights", table: "table", code: "code" };

/** An artifact in a reply (hub/artifacts.py). A tap opens it beside the chat, as the version that reply made.
 * A block with no artifact behind it is a finished build. */
export function ArtifactBlock({ block }: BlockProps) {
  const open = useOpenArtifact();
  const id = str(block.artifact);
  if (!id) return <Build block={block} />;
  const n = typeof block.n === "number" ? block.n : null;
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
