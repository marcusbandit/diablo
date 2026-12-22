import { useEffect, useState } from "react";
import { useHub } from "./hub";

/** A stored file needs the token header, so it is fetched into a blob URL. */
export function useFileUrl(fileId: string | null): { url: string | null; failed: boolean } {
  const { hub } = useHub();
  const [state, setState] = useState<{ url: string | null; failed: boolean }>({ url: null, failed: false });
  useEffect(() => {
    setState({ url: null, failed: false });
    if (!fileId) return;
    let url: string | null = null;
    let live = true;
    hub
      .fileBytes(fileId)
      .then((blob) => {
        if (!live) return;
        url = URL.createObjectURL(blob);
        setState({ url, failed: false });
      })
      .catch(() => live && setState({ url: null, failed: true }));
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [hub, fileId]);
  return state;
}
