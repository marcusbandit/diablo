// Android's own pickers: the photo picker, which needs no permission, and the file picker.
import { getDocumentAsync } from "expo-document-picker";
import { File } from "expo-file-system";
import { launchImageLibraryAsync } from "expo-image-picker";

import type { Picked } from "./drafts";

const read = (uri: string) => () => new File(uri).arrayBuffer() as Promise<BodyInit>;
const sizeOf = (uri: string, said?: number | null) => said || new File(uri).size || 0;

export async function pickPhotos(room: number): Promise<Picked[]> {
  const out = await launchImageLibraryAsync({ mediaTypes: ["images"], allowsMultipleSelection: room > 1, selectionLimit: room, quality: 0.8 });
  if (out.canceled) return [];
  return out.assets.map((a) => {
    // The picker writes every photo but a PNG again as a JPEG, yet names the type it had before.
    const png = a.uri.toLowerCase().endsWith(".png");
    const name = (a.fileName || a.uri.split("/").pop() || "photo").replace(/\.[^.]+$/, "");
    return { name: `${name}.${png ? "png" : "jpg"}`, type: png ? "image/png" : "image/jpeg", size: sizeOf(a.uri), uri: a.uri, read: read(a.uri) };
  });
}

export async function pickFiles(): Promise<Picked[]> {
  const out = await getDocumentAsync({ multiple: true, copyToCacheDirectory: true });
  if (out.canceled) return [];
  return out.assets.map((a) => ({
    name: a.name,
    type: a.mimeType || "",
    size: sizeOf(a.uri, a.size),
    uri: a.mimeType?.startsWith("image/") ? a.uri : null,
    read: read(a.uri),
  }));
}
