import type { Message } from "@diablo/hub";

/** The files that went with one of his messages. */
export function SentFiles({ meta }: { meta: Message["meta"] }) {
  const files = Array.isArray(meta?.attachments) ? (meta.attachments as { id: string; name: string; size?: number }[]) : [];
  if (!files.length) return null;
  return (
    <div className="attachments">
      {files.map((f) => (
        <span key={f.id} className="tag" title={`${f.name}${f.size ? `, ${Math.round(f.size / 1024)} KB` : ""}`}>
          {f.name}
        </span>
      ))}
    </div>
  );
}
