import type { UploadedFile } from "@diablo/hub";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { usePicture } from "./bytes";
import { useSave } from "./Sent";

const W = WORDS.attachments;

/** One message's pictures at full size. */
export function Viewer({ files, at, onMove, onClose }: { files: UploadedFile[]; at: string; onMove: (id: string) => void; onClose: () => void }) {
  const save = useSave();
  const here = Math.max(0, files.findIndex((f) => f.id === at));
  const file = files[here];
  const { url } = usePicture(file.id);
  const move = (by: number) => files.length > 1 && onMove(files[(here + by + files.length) % files.length].id);
  return (
    <Modal label={file.name} className="viewer" onClose={onClose}>
      <div
        className="viewer-in"
        onKeyDown={(e) => {
          if (e.key === "ArrowRight") move(1);
          else if (e.key === "ArrowLeft") move(-1);
        }}
      >
        <header>
          <span className="viewer-name">{file.name}</span>
          {files.length > 1 ? (
            <span className="viewer-count">
              {here + 1} / {files.length}
            </span>
          ) : null}
          <button type="button" className="ghost" onClick={() => save(file)} title={W.download} aria-label={W.download}>
            <Icon name="download" />
          </button>
          <button type="button" className="ghost" onClick={onClose} title={W.close} aria-label={W.close}>
            <Icon name="close" />
          </button>
        </header>
        <div className="viewer-stage" onClick={(e) => e.target === e.currentTarget && onClose()}>
          {url ? <img src={url} alt={file.name} /> : null}
          {files.length > 1 ? (
            <>
              <button type="button" className="ghost viewer-step back" onClick={() => move(-1)} title={W.previous} aria-label={W.previous}>
                <Icon name="chevron" size={20} />
              </button>
              <button type="button" className="ghost viewer-step on" onClick={() => move(1)} title={W.next} aria-label={W.next}>
                <Icon name="chevron" size={20} />
              </button>
            </>
          ) : null}
        </div>
      </div>
    </Modal>
  );
}
