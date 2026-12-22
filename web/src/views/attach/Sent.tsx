import type { Message, UploadedFile } from "@diablo/hub";
import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { saveBlob } from "../../lib/save";
import { useToast } from "../../lib/toast";
import { fill, WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { bytesOf, isGone, usePicture } from "./bytes";
import { pictures, sizeWords } from "./files";
import { Viewer } from "./Viewer";

const W = WORDS.attachments;

export const filesIn = (meta: Message["meta"]): UploadedFile[] => (Array.isArray(meta?.attachments) ? (meta.attachments as UploadedFile[]) : []);

/** The files that went with one of his messages: pictures to look at, the rest to download. */
export function SentFiles({ files }: { files: UploadedFile[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const [broken, setBroken] = useState<string[]>([]);
  if (!files.length) return null;
  const shown = pictures(files).filter((f) => !broken.includes(f.id));
  const rest = files.filter((f) => !shown.includes(f));
  return (
    <>
      {shown.length ? (
        <div className={`sentpics ${shown.length === 1 ? "one" : ""}`}>
          {shown.map((f) => (
            <Thumb key={f.id} file={f} onOpen={() => setOpen(f.id)} onBroken={() => setBroken((all) => [...all, f.id])} />
          ))}
        </div>
      ) : null}
      {rest.length ? (
        <div className="sentfiles">
          {rest.map((f) => (
            <FileCard key={f.id} file={f} />
          ))}
        </div>
      ) : null}
      {open ? <Viewer files={shown} at={open} onMove={setOpen} onClose={() => setOpen(null)} /> : null}
    </>
  );
}

function Thumb({ file, onOpen, onBroken }: { file: UploadedFile; onOpen: () => void; onBroken: () => void }) {
  const box = useRef<HTMLButtonElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (!box.current) return;
    const watch = new IntersectionObserver((seen) => seen.some((s) => s.isIntersecting) && setNear(true), { rootMargin: "600px" });
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  const { url, state } = usePicture(file.id, near);
  useEffect(() => {
    if (state === "failed") onBroken();
  }, [state]);
  return (
    <button ref={box} type="button" className={`sentpic ${state}`} disabled={!url} onClick={onOpen} title={file.name} aria-label={fill(W.open, { name: file.name })}>
      {url ? <img src={url} alt={file.name} onError={onBroken} /> : state === "gone" ? <span>{W.gone}</span> : null}
    </button>
  );
}

function FileCard({ file }: { file: UploadedFile }) {
  const save = useSave();
  const [gone, setGone] = useState(false);
  return (
    <button type="button" className="sentfile" disabled={gone} title={`${W.download}: ${file.name}`} onClick={() => save(file).then((ok) => ok || setGone(true))}>
      <Icon name="paperclip" size={15} />
      <span className="sentfile-name">{file.name}</span>
      <span className="sentfile-size">{gone ? W.gone : sizeWords(file.size)}</span>
    </button>
  );
}

/** Downloads a file. False when the hub no longer keeps it. */
export function useSave() {
  const { hub } = useHub();
  const toast = useToast();
  return async (file: UploadedFile): Promise<boolean> => {
    try {
      saveBlob(await bytesOf(hub, file.id), file.name);
      return true;
    } catch (e) {
      const gone = isGone(e);
      toast(gone ? W.gone : errorText(e), "fail");
      return !gone;
    }
  };
}
