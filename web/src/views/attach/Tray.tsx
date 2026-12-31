import { useEffect, useState } from "react";
import { seenUrl } from "../../lib/seen";
import { fill, WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import type { Attached } from "./files";

const W = WORDS.attachments;

export function Tray({ files, onRetry, onRemove }: { files: Attached[]; onRetry: (file: Attached) => void; onRemove: (key: string) => void }) {
  if (!files.length) return null;
  return (
    <ul className="tray">
      {files.map((f) => (
        <li key={f.key} className={`tray-file ${f.state}`} title={f.error ? `${f.name}: ${f.error}` : f.name}>
          <Preview file={f.file} />
          <span className="tray-name">{f.name}</span>
          {f.state === "uploading" ? <span className="tray-busy" role="status" aria-label={W.uploading} /> : null}
          {f.state === "failed" ? (
            <button type="button" className="ghost" onClick={() => onRetry(f)} title={W.retry} aria-label={W.retry}>
              <Icon name="retry" size={13} />
            </button>
          ) : null}
          <button type="button" className="ghost" onClick={() => onRemove(f.key)} title={fill(W.remove, { name: f.name })} aria-label={fill(W.remove, { name: f.name })}>
            <Icon name="close" size={13} />
          </button>
        </li>
      ))}
    </ul>
  );
}

function Preview({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!file.type.startsWith("image/")) return;
    let left = false;
    const mine = seenUrl(file);
    void mine.then((seen) => !left && setUrl(seen));
    return () => {
      left = true;
      void mine.then((seen) => seen && URL.revokeObjectURL(seen));
    };
  }, [file]);
  return url ? <img src={url} alt="" onError={() => setUrl(null)} /> : <Icon name="paperclip" size={14} />;
}
