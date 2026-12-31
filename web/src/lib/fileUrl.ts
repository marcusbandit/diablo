import { useEffect, useState } from "react";
import { useHub } from "./hub";
import { seenUrl } from "./seen";

/** A stored file needs the token header, so it is fetched and shown from an address of its own (seen.ts). */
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
      .then(seenUrl)
      .then((seen) => {
        url = seen;
        if (live) setState({ url, failed: !url });
        else if (url) URL.revokeObjectURL(url);
      })
      .catch(() => live && setState({ url: null, failed: true }));
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [hub, fileId]);
  return state;
}
