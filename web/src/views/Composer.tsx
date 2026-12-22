import type { BrainInfo, UploadedFile } from "@diablo/hub";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { errorText, useHub } from "../lib/hub";
import { useToast } from "../lib/toast";
import { Icon } from "../ui/Icon";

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
}) {
  const { hub } = useHub();
  const toast = useToast();
  const area = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<BlobPart[]>([]);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const [files, setFiles] = useState<UploadedFile[]>([]);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);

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

  useEffect(() => {
    return () => {
      if (timer.current) clearInterval(timer.current);
      if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
    };
  }, []);

  const uploadList = async (list: FileList | File[]) => {
    const picked = Array.from(list);
    if (!picked.length) return;
    setUploading(true);
    try {
      const done: UploadedFile[] = [];
      for (const f of picked) {
        done.push(await hub.uploadFile(f, f.name));
      }
      setFiles((prev) => [...prev, ...done]);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setUploading(false);
    }
  };

  const toggleVoice = async () => {
    if (recording) {
      recorder.current?.stop();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      toast("Voice recording is not available in this browser", "fail");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "";
      const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      chunks.current = [];
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunks.current.push(ev.data);
      };
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        if (timer.current) {
          clearInterval(timer.current);
          timer.current = null;
        }
        setRecording(false);
        setRecSeconds(0);
        const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
        if (blob.size < 200) return;
        setTranscribing(true);
        try {
          const out = await hub.transcribeAudio(blob, "voice.webm");
          const heard = (out.text || "").trim();
          if (heard) {
            onChange(value ? `${value.trimEnd()} ${heard}` : heard);
            area.current?.focus();
          } else {
            toast("Did not hear speech");
          }
        } catch (e) {
          toast(errorText(e), "fail");
        } finally {
          setTranscribing(false);
        }
      };
      recorder.current = rec;
      rec.start();
      setRecording(true);
      setRecSeconds(0);
      timer.current = setInterval(() => setRecSeconds((s) => s + 1), 1000);
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  const canSend = (value.trim().length > 0 || files.length > 0) && !uploading && !transcribing;

  const submit = () => {
    if (!canSend) return;
    const ids = files.length ? files.map((f) => f.id) : undefined;
    const text = value.trim() || "What do you make of this?";
    setFiles([]);
    onSend(text, ids);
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
        if (e.dataTransfer.files?.length) uploadList(e.dataTransfer.files);
      }}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      {files.length > 0 ? (
        <div className="composer-files">
          {files.map((f) => (
            <span key={f.id} className="file-pill">
              <Icon name="paperclip" size={12} />
              <span className="file-pill-name">{f.name}</span>
              <button
                type="button"
                className="file-pill-x"
                aria-label={`Remove ${f.name}`}
                onClick={() => setFiles((prev) => prev.filter((x) => x.id !== f.id))}
              >
                <Icon name="close" size={11} />
              </button>
            </span>
          ))}
        </div>
      ) : null}

      <textarea
        ref={area}
        rows={1}
        value={value}
        placeholder={transcribing ? "Transcribing voice note" : placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
        aria-label="Message"
      />

      <div className="composer-bar">
        <div className="composer-tools">
          <input
            ref={fileInput}
            type="file"
            multiple
            hidden
            onChange={(e) => {
              if (e.target.files?.length) uploadList(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            className="icon-btn"
            disabled={uploading}
            onClick={() => fileInput.current?.click()}
            title="Attach files"
            aria-label="Attach files"
          >
            <Icon name="paperclip" size={16} />
          </button>
          <button
            type="button"
            className={`icon-btn ${recording ? "recording" : ""}`}
            disabled={transcribing}
            onClick={toggleVoice}
            title={recording ? "Stop recording" : "Record a voice note"}
            aria-label={recording ? "Stop recording" : "Record a voice note"}
          >
            <Icon name={recording ? "stop" : "mic"} size={16} />
            {recording ? <span className="rec-time">{recSeconds}s</span> : null}
          </button>
          {brain?.model ? (
            <span className="brain-pill" title={brain.describe || `${brain.backend}: ${brain.model}`}>
              <Icon name="sparkles" size={12} />
              <span>{brain.router ? "Auto" : brain.model}</span>
            </span>
          ) : null}
        </div>

        <div className="composer-actions">
          {running && !canSend ? (
            <button type="button" className="send stop" onClick={onStop} title="Stop the turn running here">
              <Icon name="stop" size={15} />
              <span>Stop</span>
            </button>
          ) : (
            <button type="submit" className="send" disabled={!canSend} title={canSend ? "Send (Enter). Shift+Enter for a new line" : "Write something first"}>
              <Icon name="send" size={15} />
              <span>Send</span>
            </button>
          )}
        </div>
      </div>
    </form>
  );
}
