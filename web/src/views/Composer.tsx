import type { BrainInfo } from "@diablo/hub";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Target } from "../lib/draft";
import { AttachButton } from "./composer/AttachButton";
import { FilePills } from "./composer/FilePills";
import { ModelPill } from "./composer/ModelPill";
import { SendLater } from "./composer/SendLater";
import { SendButton } from "./composer/SendButton";
import { TargetBar } from "./composer/Target";
import { useFiles } from "./composer/useFiles";
import { MicButton, useVoiceNote } from "./composer/VoiceNote";

export function Composer({
  value,
  onChange,
  onSend,
  running,
  onStop,
  placeholder,
  focusKey,
  sectionKey,
  brain,
  target,
  onClearTarget,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: (text: string, attachments?: string[]) => void;
  running: boolean;
  onStop: () => void;
  placeholder: string;
  focusKey: number;
  sectionKey: string;
  brain?: BrainInfo | null;
  target: Target | null;
  onClearTarget: () => void;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  const [dragging, setDragging] = useState(false);
  const files = useFiles();
  const note = useVoiceNote((heard) => {
    onChange(value ? `${value.trimEnd()} ${heard}` : heard);
    area.current?.focus();
  });

  useLayoutEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, Math.round(window.innerHeight * 0.36))}px`;
  }, [value]);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.focus();
    if (focusKey) el.setSelectionRange(el.value.length, el.value.length);
  }, [focusKey, sectionKey]);

  const canSend = (value.trim().length > 0 || files.files.length > 0) && !files.uploading && !note.transcribing;

  const submit = () => {
    if (!canSend) return;
    const ids = files.files.length ? files.files.map((f) => f.id) : undefined;
    const text = value.trim() || "What do you make of this?";
    files.clear();
    onSend(text, ids);
  };

  const take = () => {
    onChange("");
    area.current?.focus();
  };

  return (
    <form
      className={`composer nod-composer ${canSend ? "typed" : ""} ${dragging ? "dragging" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (e.dataTransfer.files?.length) files.add(e.dataTransfer.files);
      }}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {target ? <TargetBar target={target} onClear={onClearTarget} /> : null}
      <FilePills files={files.files} onRemove={files.remove} />

      <textarea
        ref={area}
        rows={1}
        value={value}
        placeholder={note.transcribing ? "Transcribing voice note" : placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          } else if (e.key === "Escape" && target) {
            e.preventDefault();
            onClearTarget();
          }
        }}
        aria-label="Message"
      />

      <div className="composer-bar">
        <div className="composer-tools">
          <AttachButton disabled={files.uploading} onPick={files.add} />
          <MicButton note={note} />
          <ModelPill brain={brain} />
        </div>
        <div className="composer-actions">
          {sectionKey === "diablo" ? <SendLater text={value} ready={canSend && !files.files.length && !target} editing={target?.kind === "edit"} onTake={take} onBack={onChange} /> : null}
          <SendButton running={running} canSend={canSend} onStop={onStop} />
        </div>
      </div>
    </form>
  );
}
