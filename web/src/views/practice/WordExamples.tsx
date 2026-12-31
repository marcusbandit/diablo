import type { WordCard } from "@diablo/hub";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, useHub, useHubEvents } from "../../lib/hub";
import { stopReading } from "../../lib/aloud";
import { useToast } from "../../lib/toast";
import { Icon } from "../../ui/Icon";
import { Painted } from "../../ui/Painted";

/** One recording at a time: which path plays, and what plays or stops one. */
function useClip(): [string, (path: string) => void] {
  const { hub } = useHub();
  const toast = useToast();
  const [playing, setPlaying] = useState("");
  const audio = useRef<HTMLAudioElement | null>(null);
  const run = useRef(0);

  const stop = useCallback(() => {
    run.current++;
    audio.current?.pause();
    audio.current = null;
    setPlaying("");
  }, []);
  useEffect(() => stop, [stop]);

  const toggle = async (path: string) => {
    const same = path === playing;
    stop();
    if (same) return;
    stopReading();
    const mine = run.current;
    setPlaying(path);
    let url = "";
    try {
      url = URL.createObjectURL(await hub.clip(path));
      if (mine !== run.current) return;
      const player = new Audio(url);
      audio.current = player;
      await new Promise<void>((resolve, reject) => {
        player.onended = player.onpause = () => resolve();
        player.onerror = () => reject(new Error("the recording could not be played"));
        player.play().catch((e) => (mine === run.current ? reject(e) : resolve()));
      });
    } catch (e) {
      if (mine === run.current) toast(errorText(e), "fail");
    } finally {
      if (url) URL.revokeObjectURL(url);
      if (mine === run.current) stop();
    }
  };
  return [playing, (path) => void toggle(path)];
}

function Clips({ text, audio, slow, playing, toggle }: { text: string; audio: string; slow: string; playing: string; toggle: (path: string) => void }) {
  return (
    <span className="clips">
      {audio ? (
        <button type="button" className="icon-btn" aria-label={`Play ${text}`} onClick={() => toggle(audio)}>
          <Icon name={playing === audio ? "stop" : "speaking"} size={18} />
        </button>
      ) : null}
      {slow ? (
        <button type="button" className="icon-btn" aria-label={`Play ${text} slowly`} onClick={() => toggle(slow)}>
          {playing === slow ? <Icon name="stop" size={18} /> : null}
          Slower
        </button>
      ) : null}
    </span>
  );
}

/** The word and its checked sentences, each to be heard at two speeds. */
export function WordExamples({ word }: { word: string }) {
  const { hub } = useHub();
  const [card, setCard] = useState<WordCard | null>(null);
  const [playing, toggle] = useClip();
  const asked = useRef(0);

  const load = useCallback(() => {
    const ticket = ++asked.current;
    hub.wordCard(word).then(
      (found) => ticket === asked.current && setCard(found),
      () => ticket === asked.current && setCard(null),
    );
  }, [hub, word]);
  useEffect(load, [load]);
  useHubEvents((e) => {
    if (e.kind === "coach") load();
  });

  if (!card || card.word !== word || (!card.examples.length && !card.audio)) return null;
  return (
    <section className="nod-card word-card">
      <div className="word-row word-head">
        <Painted text={card.word} paint={card.paint} />
        <Clips text={card.word} audio={card.audio} slow={card.slow} playing={playing} toggle={toggle} />
      </div>
      {card.examples.map((one) => (
        <div key={one.sentence} className="word-row">
          <div className="word-example">
            <Painted text={one.sentence} paint={one.paint} />
            {one.meaning ? <span className="muted-text">{one.meaning}</span> : null}
          </div>
          <Clips text={one.sentence} audio={one.audio} slow={one.slow} playing={playing} toggle={toggle} />
        </div>
      ))}
    </section>
  );
}
