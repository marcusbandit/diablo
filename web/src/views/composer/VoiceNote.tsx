import { useEffect, useRef, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";

/** Records a voice note and hands its words to `onHeard`. */
export function useVoiceNote(onHeard: (words: string) => void) {
  const { hub } = useHub();
  const toast = useToast();
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<BlobPart[]>([]);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);
  const heardRef = useRef(onHeard);
  heardRef.current = onHeard;
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    return () => {
      if (timer.current) clearInterval(timer.current);
      if (recorder.current && recorder.current.state !== "inactive") recorder.current.stop();
    };
  }, []);

  const toggle = async () => {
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
        setSeconds(0);
        const blob = new Blob(chunks.current, { type: rec.mimeType || "audio/webm" });
        if (blob.size < 200) return;
        setTranscribing(true);
        try {
          const out = await hub.transcribeAudio(blob, "voice.webm");
          const heard = (out.text || "").trim();
          if (heard) heardRef.current(heard);
          else toast("Did not hear speech");
        } catch (e) {
          toast(errorText(e), "fail");
        } finally {
          setTranscribing(false);
        }
      };
      recorder.current = rec;
      rec.start();
      setRecording(true);
      setSeconds(0);
      timer.current = setInterval(() => setSeconds((s) => s + 1), 1000);
    } catch (e) {
      toast(errorText(e), "fail");
    }
  };

  return { recording, transcribing, seconds, toggle };
}

export function MicButton({ note }: { note: ReturnType<typeof useVoiceNote> }) {
  const label = note.recording ? "Stop recording" : "Record a voice note";
  return (
    <button
      type="button"
      className={`icon-btn ${note.recording ? "recording" : ""}`}
      disabled={note.transcribing}
      onClick={note.toggle}
      title={label}
      aria-label={label}
    >
      <Icon name={note.recording ? "stop" : "mic"} size={16} />
      {note.recording ? <span className="rec-time">{note.seconds}s</span> : null}
    </button>
  );
}
