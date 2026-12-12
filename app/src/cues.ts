// A reply's two versions, the normal text and the one with its expression cues (hub/cues.py), and the
// voice that said it. presence/cues.js is the same for the desktop.

export type Voice = { engine: string; model: string; cues: boolean; text: string };

type Reply = { text: string; expressive?: string | null; voice?: Voice | null };

const NAMES: Record<string, string> = { fish: "Fish", cartesia: "Cartesia", openai: "OpenAI", kokoro: "Kokoro", piper: "Piper" };
const CUE = /<\/?(?:whisper|emphasis|soft|fast|slow|stress|forceful)>|\[[^[\]\n]{2,30}\](?!\()/gi;

/** The words to copy: the reply with its cues when they are shown and it has any, else the normal text. */
export const written = (m: Reply, on: boolean): string => (on && m.expressive ? m.expressive : m.text);

/** The same as Markdown, each cue set as code so <soft> stays readable. Brackets the normal text holds too are no
 * cues. Cues that touch share one piece of code, and a blank of no width keeps one apart from code beside it. */
export function drawnWords(m: Reply, on: boolean): string {
  if (!on || !m.expressive) return m.text;
  const marked = m.expressive
    .replace(CUE, (cue) => (m.text.includes(cue) ? cue : `\u0001${cue}\u0002`))
    .replace(/\u0002\u0001/g, "");
  return marked
    .replace(/`\u0001/g, "`\u200b\u0001")
    .replace(/\u0002`/g, "\u0002\u200b`")
    .replace(/[\u0001\u0002]/g, "`");
}

/** "Fish s3-pro", the voice that said a reply, or "" when none did. */
export function voiceName(voice: Voice | null | undefined): string {
  if (!voice?.engine) return "";
  const name = NAMES[voice.engine] ?? voice.engine;
  return (voice.engine === "fish" || voice.engine === "cartesia") && voice.model ? `${name} ${voice.model}` : name;
}

/** Whether a reply had cues its voice was never sent, since a backup voice said it. */
export const dropped = (m: Reply): boolean => !!m.voice && !!m.expressive && m.expressive !== m.text && !m.voice.cues;
