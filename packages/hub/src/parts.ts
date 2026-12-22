export type StreamPart = { headers: Record<string, string>; body: Uint8Array<ArrayBuffer> };

/** Cuts a multipart/x-mixed-replace stream into its parts by their Content-Length, wherever its chunks end. */
export class StreamParts {
  private held: Uint8Array<ArrayBuffer> = new Uint8Array(0);

  push(chunk: Uint8Array): StreamPart[] {
    const all = new Uint8Array(this.held.length + chunk.length);
    all.set(this.held);
    all.set(chunk, this.held.length);
    const out: StreamPart[] = [];
    let at = 0;
    for (;;) {
      const end = headEnd(all, at);
      if (end < 0) break;
      const headers: Record<string, string> = {};
      for (const line of new TextDecoder().decode(all.subarray(at, end)).split("\r\n")) {
        const colon = line.indexOf(":");
        if (colon > 0) headers[line.slice(0, colon).trim().toLowerCase()] = line.slice(colon + 1).trim();
      }
      const from = end + 4;
      const length = Number(headers["content-length"]) || 0;
      if (all.length < from + length) break;
      if (length) out.push({ headers, body: all.slice(from, from + length) });
      at = from + length;
    }
    this.held = all.slice(at);
    return out;
  }
}

function headEnd(bytes: Uint8Array, from: number): number {
  for (let i = from; i + 3 < bytes.length; i++) if (bytes[i] === 13 && bytes[i + 1] === 10 && bytes[i + 2] === 13 && bytes[i + 3] === 10 && i > from) return i;
  return -1;
}
