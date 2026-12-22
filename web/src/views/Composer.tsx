import type { BrainInfo, UploadedFile } from "@diablo/hub";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { Target } from "../lib/draft";
import { Tray } from "./attach/Tray";
import { pasted } from "./attach/files";
import { useAttachments } from "./attach/useAttachments";
import { AttachButton } from "./composer/AttachButton";
import { ModelPill } from "./composer/ModelPill";
import { SendButton } from "./composer/SendButton";
import { TargetBar } from "./composer/Target";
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
  onSend: (text: string, files: UploadedFile[]) => void;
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
  const files = useAttachments(sectionKey);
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

  const canSend = (value.trim().length > 0 || files.files.length > 0) && files.ready && !note.transcribing;

  const submit = () => {
    if (!canSend) return;
    const sent = files.files.flatMap((f) => f.sent ?? []);
    const text = value.trim() || "What do you make of this?";
    files.clear();
    onSend(text, sent);
  };

  return (
    <form
      className={`composer nod-composer ${canSend ? "typed" : ""}`}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {target ? <TargetBar target={target} onClear={onClearTarget} /> : null}
      <Tray files={files.files} onRetry={files.retry} onRemove={files.remove} />

      <textarea
        ref={area}
        rows={1}
        value={value}
        placeholder={note.transcribing ? "Transcribing voice note" : placeholder}
        onChange={(e) => onChange(e.target.value)}
        onPaste={(e) => {
          const found = pasted(e.clipboardData);
          if (!found.length) return;
          e.preventDefault();
          files.add(found);
        }}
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
          <AttachButton onPick={files.add} />
          <MicButton note={note} />
          <ModelPill brain={brain} />
        </div>
        <div className="composer-actions">
          <SendButton running={running} canSend={canSend} onStop={onStop} />
        </div>
      </div>
    </form>
  );
}
