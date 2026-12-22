import { useEffect, useState } from "react";
import { WORDS } from "../../lib/words";
import { Icon } from "../../ui/Icon";

const carriesFiles = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");

/** Covers the conversation while a file is dragged over the window. A file dropped beside it never opens in the page's place. */
export function DropZone({ onDrop }: { onDrop: (files: FileList) => void }) {
  const [over, setOver] = useState(false);
  useEffect(() => {
    const enter = (e: DragEvent) => carriesFiles(e) && setOver(true);
    // Leaving the window has nothing to go to; moving between elements does.
    const leave = (e: DragEvent) => !e.relatedTarget && setOver(false);
    const stay = (e: DragEvent) => carriesFiles(e) && e.preventDefault();
    const drop = (e: DragEvent) => {
      if (carriesFiles(e)) e.preventDefault();
      setOver(false);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", stay);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", stay);
      window.removeEventListener("drop", drop);
    };
  }, []);
  if (!over) return null;
  return (
    <div className="dropzone" onDrop={(e) => onDrop(e.dataTransfer.files)}>
      <Icon name="paperclip" size={22} />
      {WORDS.attachments.drop}
    </div>
  );
}
