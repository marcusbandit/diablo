// Android's own pickers: the photo picker, which needs no permission, the file picker, and the phone's camera app.
import { getDocumentAsync } from "expo-document-picker";
import { File } from "expo-file-system";
import { getCameraPermissionsAsync, getPendingResultAsync, type ImagePickerAsset, launchCameraAsync, launchImageLibraryAsync } from "expo-image-picker";

import type { Picked } from "./drafts";

const read = (uri: string) => () => new File(uri).arrayBuffer() as Promise<BodyInit>;
const sizeOf = (uri: string, said?: number | null) => said || new File(uri).size || 0;

function photo(a: ImagePickerAsset, called: string): Picked {
  // The picker writes every photo but a PNG again as a JPEG, yet names the type it had before.
  const png = a.uri.toLowerCase().endsWith(".png");
  return { name: `${called.replace(/\.[^.]+$/, "")}.${png ? "png" : "jpg"}`, type: png ? "image/png" : "image/jpeg", size: sizeOf(a.uri), uri: a.uri, path: a.uri, read: read(a.uri) };
}

const taken = () => `photo-${new Date().toISOString().slice(0, 19).replace(/[-:]/g, "").replace("T", "-")}`;

export async function pickPhotos(room: number): Promise<Picked[]> {
  const out = await launchImageLibraryAsync({ mediaTypes: ["images"], allowsMultipleSelection: room > 1, selectionLimit: room, quality: 0.8 });
  return out.canceled ? [] : out.assets.map((a) => photo(a, a.fileName || a.uri.split("/").pop() || "photo"));
}

/**
 * Opens the phone's camera and gives the picture taken, or null when he backed out or said no to the
 * permission. `refused` is when Android will not ask him again.
 */
export async function takePhoto(): Promise<Picked | null | "refused" | "failed"> {
  try {
    const out = await launchCameraAsync({ mediaTypes: ["images"], quality: 0.8 });
    if (out.canceled || !out.assets.length) return null;
    return photo(out.assets[0], taken());
  } catch {
    const asked = await getCameraPermissionsAsync().catch(() => null);
    if (!asked || asked.granted) return "failed";
    return asked.canAskAgain ? null : "refused";
  }
}

/** What he took or picked while Android had closed the app behind the camera. */
export async function pickedWhileAway(): Promise<Picked[]> {
  const out = await getPendingResultAsync().catch(() => null);
  return out && "assets" in out && out.assets ? out.assets.map((a) => photo(a, a.fileName || taken())) : [];
}

export async function pickFiles(): Promise<Picked[]> {
  const out = await getDocumentAsync({ multiple: true, copyToCacheDirectory: true });
  if (out.canceled) return [];
  return out.assets.map((a) => ({
    name: a.name,
    type: a.mimeType || "",
    size: sizeOf(a.uri, a.size),
    uri: a.mimeType?.startsWith("image/") ? a.uri : null,
    path: a.uri,
    read: read(a.uri),
  }));
}
