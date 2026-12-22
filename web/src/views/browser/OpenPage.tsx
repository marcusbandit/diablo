import { useState } from "react";
import { Icon } from "../../ui/Icon";
import { Modal } from "../../ui/Modal";
import { Live } from "./Live";
import { WORDS } from "./words";

/** The live page in a dialog. `onEnd` hears whether he finished what he was asked to do there. */
export function LivePage({ conv, address, onEnd }: { conv: string; address?: string; onEnd: (done: boolean) => void }) {
  const [asked, setAsked] = useState(false);
  return (
    <Modal label={WORDS.title} className="web-modal" onClose={() => setAsked(true)}>
      <Live conv={conv} address={address} leave={asked} onEnd={onEnd} />
    </Modal>
  );
}

/** The button of a card that asks him to do something on a page: it opens that page, and Done there is his answer. */
export function OpenPage({ conv, disabled, onDone }: { conv: string; disabled?: boolean; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="button primary web-open" disabled={disabled} onClick={() => setOpen(true)}>
        <Icon name="browser" size={16} /> {WORDS.live.open}
      </button>
      {open ? (
        <LivePage
          conv={conv}
          onEnd={(done) => {
            setOpen(false);
            if (done) onDone();
          }}
        />
      ) : null}
    </>
  );
}
