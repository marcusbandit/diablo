import type { BrainInfo, UploadedFile } from "@diablo/hub";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { Target } from "../lib/draft";
import { Tray } from "./attach/Tray";
import type { Attachments } from "./attach/useAttachments";
import { AttachButton } from "./composer/AttachButton";
import { ModelPill } from "./composer/ModelPill";
import { SendLater } from "./composer/SendLater";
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
  files,
  canAttach,
  target,
  onClearTarget,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: (text: string, added: UploadedFile[], now?: boolean) => void;
  running: boolean;
  onStop: () => void;
  placeholder: string;
  focusKey: number;
  sectionKey: string;
  brain?: BrainInfo | null;
  files: Attachments;
  canAttach: boolean;
  target: Target | null;
  onClearTarget: () => void;
}) {
  const area = useRef<HTMLTextAreaElement>(null);
  const note = useVoiceNote((heard) => {
    onChange(value ? `${value.trimEnd()} ${heard}` : heard);
    area.current?.focus();
  });

  useLayoutEffect(() => {
    const el = area.current;
    if (el && document.activeElement === el && el.selectionEnd === el.value.length) el.scrollTop = el.scrollHeight;
  }, [value]);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.focus();
    if (focusKey) el.setSelectionRange(el.value.length, el.value.length);
  }, [focusKey, sectionKey]);

  const canSend = (value.trim().length > 0 || files.files.length > 0) && files.ready && !note.transcribing;

  const submit = (now = false) => {
    files.remind();
    if (!canSend) return;
    const sent = files.files.flatMap((f) => f.sent ?? []);
    const text = value.trim() || "What do you make of this?";
    files.clear();
    onSend(text, sent, now);
  };

  const take = () => {
    onChange("");
    area.current?.focus();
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

      <div className="composer-field" data-value={value}>
        <textarea
          ref={area}
          rows={1}
          value={value}
          placeholder={note.transcribing ? "Transcribing voice note" : placeholder}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit(e.ctrlKey || e.metaKey);
            } else if (e.key === "Escape" && target) {
              e.preventDefault();
              onClearTarget();
            }
          }}
          aria-label="Message"
        />
      </div>

      <div className="composer-bar">
        <div className="composer-tools">
          {canAttach ? <AttachButton onPick={files.add} /> : null}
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
