import { useEffect, useMemo, useRef, useState } from "react";
import { errorText, useHub } from "../lib/hub";
import { keepFocus, PAGE_SANDBOX, pageDoc, readsAhead, STILL_SANDBOX, stillDoc } from "../lib/sandbox";
import { ONLINE_WORDS as W } from "../lib/onlineWords";
import { Icon } from "./Icon";
import { Modal } from "./Modal";

/** A page as it goes out, in the frame every page of his making runs in (lib/sandbox.ts). */
function Frame({ page, scripts }: { page: string; scripts: boolean }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const runs = scripts && "trustedTypes" in window; // without it the sandbox has a hole
  const doc = useMemo(() => {
    const style = getComputedStyle(document.documentElement);
    return runs ? pageDoc(page, style, readsAhead(navigator.userAgent)) : stillDoc(page, style);
  }, [page, runs]);
  useEffect(() => (frame.current ? keepFocus(frame.current) : undefined), []);
  return <iframe ref={frame} className="artframe" sandbox={runs ? PAGE_SANDBOX : STILL_SANDBOX} referrerPolicy="no-referrer" srcDoc={doc} title={W.whole} />;
}

/** The button that opens the whole of what would go online. With `known` it is there already; else the hub is asked for that version. */
export function OutPage({ artifact, version, known }: { artifact: string; version: number; known?: { page: string; kind: string } }) {
  const { hub } = useHub();
  const [open, setOpen] = useState(false);
  const [found, setFound] = useState(known ?? null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (known) setFound(known);
  }, [known]);
  useEffect(() => {
    if (!open || found) return;
    let gone = false;
    setError("");
    hub.onlineLook(artifact, version).then(
      (look) => !gone && setFound(look),
      (e: unknown) => !gone && setError(errorText(e)),
    );
    return () => {
      gone = true;
    };
  }, [open, found, hub, artifact, version]);
  return (
    <>
      <button type="button" className="button small out-open" onClick={() => setOpen(true)}>
        <Icon name="eye" size={15} />
        {W.show}
      </button>
      {open ? (
        <Modal label={W.whole} className="out-whole" onClose={() => setOpen(false)}>
          <button type="button" className="ghost arttool out-close" aria-label={W.close} title={W.close} onClick={() => setOpen(false)}>
            <Icon name="close" size={17} />
          </button>
          {found ? <Frame page={found.page} scripts={found.kind === "html"} /> : <div className="artnote" role="status">{error || W.loading}</div>}
        </Modal>
      ) : null}
    </>
  );
}
