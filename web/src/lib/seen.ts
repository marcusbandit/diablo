const DRAWN = /^(image|video|audio)\/[\w.+-]+$/;

/** The address a stored picture, drawing or video is shown at, or null when it is none of them. */
export async function seenUrl(blob: Blob): Promise<string | null> {
  const type = blob.type.split(";")[0].trim().toLowerCase();
  if (!DRAWN.test(type)) return null;
  if (!/xml|svg/.test(type)) return URL.createObjectURL(blob);
  if (type !== "image/svg+xml") return null;
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return `data:image/svg+xml;base64,${btoa(text)}`;
}
