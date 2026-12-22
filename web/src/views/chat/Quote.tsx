import type { Message } from "@diablo/hub";

const NAMES: Record<string, string> = { diablo: "Diablo", milim: "Milim" };

export function nameOf(message: Message): string {
  if (message.role === "user") return "You";
  return NAMES[String(message.meta?.persona)] ?? "Diablo";
}

/** The message one of his lines replies to, above the line. */
export function Quote({ meta }: { meta: Message["meta"] }) {
  const link = meta?.reply_to as { speaker?: string; excerpt?: string } | undefined;
  if (!link || typeof link !== "object" || !link.excerpt) return null;
  return (
    <blockquote className="quote">
      <span className="who">{NAMES[String(link.speaker)] ?? "You"}</span>
      <span>{link.excerpt}</span>
    </blockquote>
  );
}
