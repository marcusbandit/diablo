/** A recording as the wav the hub's speech to text takes: 16 kHz, one channel, 16 bits. */

export const RATE = 16000;

/** Samples at one rate brought to another by averaging the ones that fall together. */
export function resample(samples: Float32Array, from: number, to = RATE): Float32Array {
  if (from <= to) return samples;
  const ratio = from / to;
  const out = new Float32Array(Math.floor(samples.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(samples.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let k = start; k < end; k++) sum += samples[k];
    out[i] = sum / Math.max(1, end - start);
  }
  return out;
}

export function rms(samples: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return samples.length ? Math.sqrt(sum / samples.length) : 0;
}

export function encodeWav(pieces: Float32Array[], rate = RATE): ArrayBuffer {
  const count = pieces.reduce((n, p) => n + p.length, 0);
  const buffer = new ArrayBuffer(44 + count * 2);
  const view = new DataView(buffer);
  const text = (at: number, s: string) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + count * 2, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, count * 2, true);
  let at = 44;
  for (const piece of pieces) {
    for (let i = 0; i < piece.length; i++, at += 2) {
      const v = Math.max(-1, Math.min(1, piece[i]));
      view.setInt16(at, v < 0 ? v * 0x8000 : v * 0x7fff, true);
    }
  }
  return buffer;
}
