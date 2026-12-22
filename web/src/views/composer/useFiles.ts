import type { UploadedFile } from "@diablo/hub";
import { useCallback, useState } from "react";
import { errorText, useHub } from "../../lib/hub";
import { useToast } from "../../lib/toast";

/** The files he attached to the message he is writing. Each one uploads as he picks it. */
export function useFiles() {
  const { hub } = useHub();
  const toast = useToast();
  const [files, setFiles] = useState<UploadedFile[]>([]);
  const [uploading, setUploading] = useState(false);

  const add = async (list: FileList | File[]) => {
    const picked = Array.from(list);
    if (!picked.length) return;
    setUploading(true);
    try {
      const done: UploadedFile[] = [];
      for (const f of picked) {
        done.push(await hub.uploadFile(f, f.name));
      }
      setFiles((prev) => [...prev, ...done]);
    } catch (e) {
      toast(errorText(e), "fail");
    } finally {
      setUploading(false);
    }
  };

  const remove = useCallback((id: string) => setFiles((prev) => prev.filter((x) => x.id !== id)), []);
  const clear = useCallback(() => setFiles([]), []);

  return { files, uploading, add, remove, clear };
}
