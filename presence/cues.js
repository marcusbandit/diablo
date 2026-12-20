.pragma library
// A reply's two versions, the normal text and the one with its expression cues (hub/cues.py), and the
// voice that said it. Pure, so tests/presence/cues.test.mjs runs the same code in node.

const NAMES = { fish: "Fish", cartesia: "Cartesia", openai: "OpenAI", kokoro: "Kokoro", piper: "Piper" };
const CUE = /<\/?(?:whisper|emphasis|soft|fast|slow|stress|forceful)>|\[[^\[\]\n]{2,30}\](?!\()/gi;

// What to show: the reply with its cues when they are wanted and it has any, else the normal text.
function shown(text, expressive, on) {
    return on && expressive ? expressive : text;
}

// The expressive text as Markdown with every cue set as code, so <soft> is not read as HTML. Brackets
// the normal text holds too are not cues. Cues that touch share one piece of code, and a blank of no
// width keeps one apart from code beside it.
function markdown(text, expressive) {
    return expressive.replace(CUE, cue => text.includes(cue) ? cue : "\u0001" + cue + "\u0002")
        .replace(/\u0002\u0001/g, "")
        .replace(/`\u0001/g, "`\u200b\u0001")
        .replace(/\u0002`/g, "\u0002\u200b`")
        .replace(/[\u0001\u0002]/g, "`");
}

// "Fish s3-pro", from the {engine, model} that said a reply, or "".
function voiceName(voice) {
    if (!voice || !voice.engine)
        return "";
    const name = NAMES[voice.engine] ?? voice.engine;
    return ["fish", "cartesia"].includes(voice.engine) && voice.model ? name + " " + voice.model : name;
}

// Whether a reply had cues that its voice was never sent, since a backup voice said it.
function dropped(text, expressive, voice) {
    return !!voice && !!expressive && expressive !== text && voice.cues === false;
}
