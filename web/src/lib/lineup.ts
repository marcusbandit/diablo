import type { QueuedLine } from "@diablo/hub";

/** The lines with one put before another, or last for null. */
export function moved(lines: QueuedLine[], clientId: string, before: string | null): QueuedLine[] {
  const line = lines.find((x) => x.client_id === clientId);
  if (!line || before === clientId) return lines;
  const rest = lines.filter((x) => x !== line);
  const at = before == null ? rest.length : rest.findIndex((x) => x.client_id === before);
  return at < 0 ? lines : [...rest.slice(0, at), line, ...rest.slice(at)];
}

/** Where a row dragged to `y` goes: how many of the other rows have their middle above it. */
export function placeAt(middles: number[], y: number): number {
  return middles.filter((middle) => middle < y).length;
}
