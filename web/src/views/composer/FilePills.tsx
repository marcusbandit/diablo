import type { UploadedFile } from "@diablo/hub";
import { Icon } from "../../ui/Icon";

export function FilePills({ files, onRemove }: { files: UploadedFile[]; onRemove: (id: string) => void }) {
  if (!files.length) return null;
  return (
    <div className="composer-files">
      {files.map((f) => (
        <span key={f.id} className="file-pill">
          <Icon name="paperclip" size={12} />
          <span className="file-pill-name">{f.name}</span>
          <button type="button" className="file-pill-x" aria-label={`Remove ${f.name}`} onClick={() => onRemove(f.id)}>
            <Icon name="close" size={11} />
          </button>
        </span>
      ))}
    </div>
  );
}
