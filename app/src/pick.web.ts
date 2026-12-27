// The browser has one picker for photos and files alike.
import { getDocumentAsync } from "expo-document-picker";

import type { Picked } from "./drafts";

export async function pickFiles(): Promise<Picked[]> {
  const out = await getDocumentAsync({ multiple: true, base64: false });
  if (out.canceled) return [];
  return out.assets.flatMap((a) => {
    const file = a.file;
    if (!file) return [];
    return [{ name: file.name, type: file.type, size: file.size, uri: file.type.startsWith("image/") ? a.uri : null, read: async () => file }];
  });
}

export const pickPhotos = (_room: number) => pickFiles();

export const takePhoto = async (): Promise<Picked | null | "refused" | "failed"> => (await pickFiles())[0] ?? null;

export const takenWhileAway = (_since: number): Picked | null => null;

export const shrinkPhoto = async (p: Picked, _edge: number): Promise<Picked> => p;
