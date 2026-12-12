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
// the normal text holds too are not cues.
function markdown(text, expressive) {
    return expressive.replace(CUE, cue => text.includes(cue) ? cue : "`" + cue + "`");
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
