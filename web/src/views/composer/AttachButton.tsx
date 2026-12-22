import { useRef } from "react";
import { Icon } from "../../ui/Icon";

export function AttachButton({ onPick }: { onPick: (files: FileList) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          if (e.target.files?.length) onPick(e.target.files);
          e.target.value = "";
        }}
      />
      <button type="button" className="icon-btn" onClick={() => input.current?.click()} title="Attach files" aria-label="Attach files">
        <Icon name="paperclip" size={16} />
      </button>
    </>
  );
}
