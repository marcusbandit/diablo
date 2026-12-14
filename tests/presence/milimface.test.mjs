// How Milim's face is chosen, presence/milimface.js, run in node: `node --test tests/presence/milimface.test.mjs`.
// The one that matters most: every face Marcus drew has a moment to appear.
import { readFileSync, existsSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const read = path => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");
const source = read("presence/milimface.js").replace(/^\.pragma library\s*$/m, "");
const { start, step, leave, mouth, retake, saying, boil } = new Function(`${source}; return { start, step, leave, mouth, retake, saying, boil };`)();
const table = JSON.parse(read("assets/faces/milim/moments.json"));
const drawn = JSON.parse(read("assets/faces/milim/faces.json"));
const FACES = Object.keys(drawn);
const { timing } = table;

function dice(seed) {
    let n = seed;
    return () => (n = (n * 16807) % 2147483647) / 2147483647;
}

// One orb, stepped the way Orb.qml does it: at every signal and whenever the chooser asks to be woken.
function orb(seed = 7) {
    const s = start(), rand = dice(seed), worn = [];
    const me = {
        now: 1_000_000, s, worn,
        look(sig) {
            const was = s.face;
            me.wait = step(s, me.now, table, sig, rand);
            if (s.face !== was)
                worn.push({ face: s.face, at: me.now, key: s.key });
            return s.face;
        },
        stay(sig, ms) {
            const end = me.now + ms;
            me.look(sig);
            while (me.now + me.wait < end) {
                me.now += me.wait;
                me.look(sig);
            }
            me.now = end;
            return me.look(sig);
        },
    };
    return me;
}

let lines = 0;
const say = feeling => ({ state: "speaking", said: { feeling, line: `l${++lines}` } });

// Only what really reaches her: the feelings the hub can name, the moments the ears send, the ears' own states.
const EARS_MOMENTS = [...read("voice/feedback.py").matchAll(/_moment\("(\w+)"\)/g)].map(m => m[1]);
const HUB_FEELINGS = [...read("hub/feelings.py").split("FEELINGS = {")[1].split("\n}")[0].matchAll(/^ {4}"(\w+)":/gm)].map(m => m[1]);
// shell.qml hands the orb a state only while she is awake, so off and untrained never reach her face there.
const STATES = ["listening", "thinking", "presenting"];

test("the sheet has 35 faces, and every part of each is a file", () => {
    assert.equal(FACES.length, 35);
    assert.ok(!FACES.includes("worried-2"));
    for (const [face, parts] of Object.entries(drawn)) {
        assert.ok(parts.eyes && parts.mouths, face);
        for (const [part, name] of Object.entries(parts))
            if (!["tilt", "blinks", "shut"].includes(part))
                assert.ok(existsSync(new URL(`../../assets/faces/milim/${part}/${name}.png`, import.meta.url)), `${face} ${part}`);
    }
});

test("the table names the hub's feelings, the ears' moments and only faces that exist", () => {
    assert.deepEqual(Object.keys(table.feelings).sort(), [...HUB_FEELINGS].sort());
    assert.ok(EARS_MOMENTS.length >= 3);
    for (const moment of EARS_MOMENTS)
        assert.ok(table.moments[moment], `nothing to wear for ${moment}`);
    for (const pool of [...Object.values(table.feelings), ...Object.values(table.moments), ...Object.values(table.states), timing.wind.map(([face]) => face)]) {
        assert.ok(pool.length > 0);
        for (const face of pool)
            assert.ok(drawn[face], `${face} is not drawn`);
    }
});

test("every face Marcus drew gets worn, in moments that really come", () => {
    const seen = new Set();
    for (const feeling of HUB_FEELINGS) {
        const me = orb();
        for (let i = 0; i < 12; i++)
            me.stay(say(feeling), 6000);
        me.worn.forEach(w => seen.add(w.face));
    }
    const spokenOnly = new Set(seen);
    for (const moment of EARS_MOMENTS) {
        const me = orb();
        for (let i = 0; i < 12; i++) {
            me.stay({ state: "asleep", moment }, 1800);
            me.stay({ state: "asleep" }, 30000);
        }
        me.worn.forEach(w => seen.add(w.face));
    }
    for (const state of STATES) {
        const me = orb();
        me.stay({ state }, 120000);
        me.worn.forEach(w => seen.add(w.face));
    }
    const missing = FACES.filter(face => !seen.has(face));
    assert.deepEqual(missing, [], `never worn: ${missing.join(", ")}`);
    assert.ok(spokenOnly.size >= 33, "most of them have to come while she talks, which is when she is looked at");
});

test("no face is crowded out: an ordinary mix of talk shows all 35 and lets none take over", () => {
    const me = orb(3), rand = dice(11), time = {};
    for (let turn = 0; turn < 400; turn++) {
        me.stay({ state: "listening" }, 3000 + rand() * 4000);
        const heard = { feeling: HUB_FEELINGS[Math.floor(rand() * HUB_FEELINGS.length)], at: me.now, why: "heard" };
        me.stay({ state: "thinking", felt: heard }, 2000 + rand() * 9000);
        for (let i = 0; i < 1 + rand() * 4; i++)
            me.stay(say(HUB_FEELINGS[Math.floor(rand() * HUB_FEELINGS.length)]), 1500 + rand() * 4000);
        me.stay({ state: "asleep" }, rand() < 0.3 ? 25000 : 3000);
    }
    me.worn.forEach((w, i) => time[w.face] = (time[w.face] ?? 0) + ((me.worn[i + 1]?.at ?? me.now) - w.at));
    const total = Object.values(time).reduce((a, b) => a + b);
    assert.equal(Object.keys(time).length, 35);
    for (const [face, ms] of Object.entries(time))
        assert.ok(ms / total < 0.15, `${face} is up ${Math.round(100 * ms / total)}% of the time`);
});

test("a face stays up long enough to be read, however fast the sentences come", () => {
    const me = orb();
    const feelings = ["joke", "worried", "proud", "sad", "excited"];
    me.stay({ state: "listening" }, 9000);
    for (let i = 0; i < 40; i++)
        me.stay(say(feelings[i % feelings.length]), 400);
    const spoken = me.worn.filter(w => w.key.startsWith("say:"));
    assert.ok(spoken.length > 5);
    for (let i = 1; i < spoken.length; i++)
        assert.ok(spoken[i].at - spoken[i - 1].at >= timing.hold, `${spoken[i - 1].face} was up ${spoken[i].at - spoken[i - 1].at} ms`);
});

test("listening and thinking turn calmly, and going from one to the other is not a change by itself", () => {
    const me = orb();
    me.stay({ state: "listening" }, 60000);
    for (let i = 1; i < me.worn.length; i++) {
        assert.ok(me.worn[i].at - me.worn[i - 1].at >= timing.rotate[0]);
        assert.notEqual(me.worn[i].face, me.worn[i - 1].face);
    }
    const two = orb();
    two.look({ state: "listening" });
    while (!table.states.thinking.includes(two.s.face)) {
        two.now += two.wait;
        two.look({ state: "listening" });
    }
    const before = two.s.face;
    two.now += 100;
    assert.equal(two.look({ state: "thinking" }), before);
});

test("the feeling of the first sentence shows before she makes a sound", () => {
    const me = orb();
    me.stay({ state: "thinking" }, 2000);
    const face = me.look({ state: "thinking", felt: { feeling: "sorry", at: me.now, why: "reply" } });
    assert.ok(table.feelings.sorry.includes(face));
    me.now += 700;
    assert.equal(me.look(say("sorry")), face, "and stays when the sound starts");
});

test("what he said shows on her face, then she goes back to thinking", () => {
    const me = orb();
    me.stay({ state: "thinking" }, 2000);
    const felt = { feeling: "sad", at: me.now, why: "heard" };
    assert.ok(table.feelings.sad.includes(me.look({ state: "thinking", felt })));
    me.stay({ state: "thinking", felt }, timing.react + 100);
    assert.equal(me.s.key, "thinking");
});

test("a frown lands: the face of her last sentence stays a few seconds, then she winds down to sleep", () => {
    const me = orb();
    me.stay({ state: "thinking" }, 2000);
    const face = me.stay(say("annoyed"), 2500);
    assert.equal(me.stay({ state: "asleep" }, timing.after - 100), face);
    me.worn.length = 0;
    me.stay({ state: "asleep" }, 24000 - timing.after);
    assert.deepEqual(me.worn.map(w => w.face), ["sleepy-1", "sleepy-2", "sleepy-3", "sleepy-4"]);
});

test("a long last sentence, with no step while it was said, lands just as long", () => {
    const me = orb();
    const face = me.look(say("annoyed"));
    me.now += 12000;
    me.look({ state: "asleep" });
    me.now += timing.after - 10;
    assert.equal(me.look({ state: "asleep" }), face);
});

test("an orb that only just appeared, asleep, sleeps", () => {
    assert.equal(orb().look({ state: "asleep" }), "sleepy-4");
});

test("the next sentence of the same feeling keeps the face, until it has been up a while", () => {
    const me = orb();
    const first = me.stay(say("joke"), 2000);
    assert.equal(me.look(say("joke")), first);
    me.now += timing.again;
    assert.notEqual(me.look(say("joke")), first);
});

test("her drawn mouth shows before, in the pauses and after, and the sounds in between", () => {
    // As voice/mouth.py writes it: a rest after a sound says when her voice was gone.
    const cues = [[0.1, "open"], [0.3, "rest"], [0.4, "ee"], [0.62, "rest", 0.54], [1.4, "oo"], [1.62, "rest", 1.54]];
    const at = (t, shut = false) => mouth(cues, t, 2, timing, shut);
    assert.equal(at(-0.1), "");
    assert.equal(at(0.05), "");
    assert.equal(at(0.2), "open");
    assert.equal(at(0.35), "rest", "a short rest between two sounds is no pause");
    assert.equal(at(0.35, true), "", "closed lips are closed lips, so a drawn mouth like that takes it");
    assert.equal(at(0.5), "ee");
    assert.equal(at(0.55), "", "a pause starts as soon as her voice is gone");
    assert.equal(at(0.9), "", "a pause is");
    assert.equal(at(1.5), "oo");
    assert.equal(at(1.7), "");
    assert.equal(at(2.5), "");
});

test("the lips close for an m, b or p, also right before and right after a pause", () => {
    const cues = [[0.1, "open"], [0.3, "rest"], [0.52, "rest", 0.52], [1.4, "rest"], [1.5, "mid"], [1.6, "rest"], [1.8, "ee"], [2.02, "rest", 1.94]];
    const at = t => mouth(cues, t, 3, timing, false);
    assert.deepEqual([0.25, 0.35, 0.6, 1.39, 1.45, 1.55, 1.7, 1.85, 2].map(at), ["open", "rest", "", "", "rest", "mid", "rest", "ee", ""]);
});

test("a track from the loudness alone keeps every sound and shows her mouth in its pauses", () => {
    const cues = [[0, "open"], [0.4, "mid"], [0.48, "rest"], [0.8, "open"], [1, "rest"], [1.1, "mid"]];
    const at = t => mouth(cues, t, 2, timing, false);
    assert.deepEqual([0.3, 0.45, 0.5, 0.9, 1.05, 1.2].map(at), ["open", "mid", "", "open", "rest", "mid"]);
});

test("a short last sentence still gets its face, and it is the one that stays", () => {
    const me = orb();
    me.stay(say("joke"), 1000);
    assert.ok(table.feelings.joke.includes(me.stay(say("sad"), 1000)));
    const face = me.look({ state: "asleep" });
    assert.ok(table.feelings.sad.includes(face), face);
    assert.equal(me.stay({ state: "asleep" }, timing.after - 100), face);
});

test("a mouth is never drawn the same way twice in a row", () => {
    const rand = dice(5), seen = new Set();
    for (let i = 0, take = 1; i < 300; i++) {
        const next = retake(take, rand);
        assert.notEqual(next, take);
        seen.add(take = next);
    }
    assert.deepEqual([...seen].sort(), [1, 2, 3]);
});

test("each stretch of a line has its own feeling", () => {
    const track = [[0, "sorry"], [1.5, "hopeful"]];
    assert.deepEqual(saying(track, 0.2), { feeling: "sorry", part: 0 });
    assert.deepEqual(saying(track, 1.6), { feeling: "hopeful", part: 1 });
    assert.deepEqual(saying(track, -0.2), { feeling: "sorry", part: 0 });
    assert.equal(saying([], 1).feeling, "");
});

test("the boil is a shiver, never a move", () => {
    for (let frame = 1; frame <= 4; frame++)
        for (const part of [0, 1, 2])
            assert.ok(boil(frame, part).every(v => Math.abs(v) <= 2.5));
});

test("her head, the glow around it and a mouth for every sound are cut", () => {
    for (const name of ["back", "front", "rim", "haze", "halo", "eyes/sleepy-2", "through/sleepy-2", ...["rest", "open", "mid", "fv", "oo", "l", "ee", "h"].flatMap(shape => [1, 2, 3].map(take => `talk/${shape}-${take}`))])
        assert.ok(existsSync(new URL(`../../assets/faces/milim/${name}.png`, import.meta.url)), name);
});

test("between two answers, or with its feelings not read yet, she keeps the face she is in", () => {
    const me = orb();
    me.stay(say("annoyed"), 3000);
    const face = me.s.face;
    assert.equal(me.stay({ state: "speaking", said: { feeling: "", line: "" } }, 3000), face);
    const late = orb(11);
    const felt = { feeling: "excited", at: late.now, why: "reply" };
    const line = { state: "speaking", said: { feeling: "", line: "a/0" }, felt };
    late.stay(line, timing.react + 2000);
    assert.ok(table.feelings.excited.includes(late.s.face));
});

test("called back an hour after Diablo took over, she listens instead of finishing her old face", () => {
    const me = orb();
    me.stay(say("annoyed"), 3000);
    leave(me.s);
    me.now += 3_600_000;
    assert.ok(table.states.listening.includes(me.look({ state: "listening" })));
});
