import { useEffect, useRef, useState } from "react";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";
import { pasted } from "./files";

const carriesFiles = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");

const elsewhere = (at: EventTarget | null) =>
  at instanceof Element && !at.closest(".composer") && !!at.closest("input, textarea, select, [contenteditable], dialog");

export function Intake({ onFiles }: { onFiles: (files: Iterable<File>) => void }) {
  const [over, setOver] = useState(false);
  const take = useRef(onFiles);
  take.current = onFiles;
  useEffect(() => {
    const paste = (e: ClipboardEvent) => {
      if (e.defaultPrevented || !e.clipboardData || elsewhere(e.target)) return;
      const files = pasted(e.clipboardData);
      if (!files.length) return;
      e.preventDefault();
      take.current(files);
    };
    const enter = (e: DragEvent) => carriesFiles(e) && setOver(true);
    const leave = (e: DragEvent) => !e.relatedTarget && setOver(false);
    const stay = (e: DragEvent) => carriesFiles(e) && e.preventDefault();
    const drop = (e: DragEvent) => {
      if (carriesFiles(e)) e.preventDefault();
      setOver(false);
    };
    window.addEventListener("paste", paste);
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", stay);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("paste", paste);
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", stay);
      window.removeEventListener("drop", drop);
    };
  }, []);
  if (!over) return null;
  return (
    <div className="dropzone" onDrop={(e) => onFiles(e.dataTransfer.files)}>
      <Icon name="paperclip" size={22} />
      {WORDS.attachments.drop}
    </div>
  );
}
