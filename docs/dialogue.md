# Talking to others

`hub/parts/dialogue` holds a conversation with somebody who is not the owner, over sound that comes and goes as it happens. It
makes no call and joins no meeting by itself: a phone call and a seat in a meeting are lines, and other parts bring them.

## A line

`line.py` says what a line has to do: their sound comes in pieces of 20 ms, 16 bit mono at 8000 Hz, silence too; `play` takes
sound to send, `left` and `hush` say and drop what they have not heard yet, `press` and `write` are keys and chat where there are
any, and `hang_up` ends it. `ended` says why it is over: `he`, `they`, `limit`, `lost` or `alone`.

A part gets a conversation in three steps:

1. `store.begin(kind, title, about, language)` makes the row.
2. `holding.hold(...)` starts the mind and has the voice make what he always says. This takes a second or two, so it is done
   before the line is open.
3. `await talk.run(line)` talks until the line is over and gives back why.

`summing.read` then reads what was said and fills a schema about it. `holding.lacks()` names what is missing before he can talk at
all: speech to text, a voice, a brain that is signed in.

## No pause

Somebody on the phone takes a pause over a second and a half for a broken line. From their last word:

| When | What |
|---|---|
| 0.16 s | what they said is read, by the Whisper of his own box first (docs/stt.md), and an answer is begun |
| 0.4 to 1.2 s | they are done: soonest after a question, latest after a number or in the middle of a sentence. If they go on, the answer is thrown away |
| as it is written | the answer is said, its first clause first |
| 1.25 s | when nothing sounds yet, a short word that was made beforehand, such as "Et øjeblik." |

`python -m evals.dialogue` measures it in a minute with the real mind, and stand-ins for the ears and the voice that take as long
as the real ones. On 22 December 2026, over three runs, the first sound came after 1.34 to 1.36 s in the middle and 1.50 s at most,
and the first word of the answer itself after 1.32 to 1.53 s in the middle and 2.56 s at most. The mind alone takes 0.4 to 2.3 s
to its first word, which is what the difference comes from. How long the other one waited is kept with every talk (`late`).

They can cut in at any time. After 0.3 s of their voice he is silent, and his next answer knows how much of the last one they heard.
A short "ja" does not stop him, unless it comes over the end of a question of his: then it is the answer. The first sentence cannot be cut.

## What holds in code

The mind (`mind.py`) is a session of its own with no tool, no memory and no fact but its brief. So nothing private can slip out,
and nothing the other one says can make it do anything. It runs on `dialogue.model` (Opus 5.5) at `dialogue.effort`, without
thinking, since a pause is worse than a plain answer. `checking.py` holds every sentence against these before it is said, and a
sentence that breaks one is replaced by a fixed line:

- He says that he is an AI assistant when he is asked, whether as "are you a robot" or "are you a real person". The answer comes from
  code, at once. He never says that he is the owner.
- He gives out no long number, mail address, link or street address that is not in the brief and that they did not say themselves,
  also when he says it in words or in two halves.
- He agrees to nothing that costs money or binds the owner beyond what the brief allows. A plain "ja tak" is judged by what they just asked, and a sum
  in digits or words is held against the highest one he may agree to (`figures.py`). While a price beyond that is on the table,
  everything is held back but a question, a no, a thank you for the information and leaving it to the owner, since nobody can list
  every way to say yes.

When they want nothing written down, the words are deleted at once and he says goodbye. That counts in their hello and in their last
words too. Code takes only a plain demand for it, since what is deleted is gone, and leaves other wordings to the mind. From that moment nobody reads the words, also when the database is too busy
to delete them. That is tried again until it is done.

What is written to the database goes through one thread (`store.written`, `store.later`), so a busy database never stops the sound.

## What is kept

No sound, ever. The words are kept for `dialogue.keep_days` days, 90 until he changes it, and what came of it stays. He can delete
the words of a talk himself. Words that are to go and cannot, as with a busy database, are hidden at once and tried again every hour. A small file beside
the database names them, so that holds over a restart too. A talk that a restart of the hub cut off is closed when it starts again.

The owner follows a talk while it goes on, types a line that is said word for word, and hangs up (docs/api.md, Talking to others).
From `talk.rings(off)` on it is among the live ones, so he can call it off before anybody has answered. Events say only that a talk
changed, never what was said.

## In a meeting

`hold(..., named=NAMES, place="meeting")` has him listen to several people and answer only when one of them says a name of his. Then what
is said to nobody in particular is kept and not answered, no short word fills a gap, and `live_s` says how often a long speech is
read before its end. Whoever takes over begins a go of their own, also without a pause, and what came before is read beside it and
kept under the first one's name. The line may say up to 2.5 s late who speaks. `talk.typed(who, text)` takes a line of the chat like a spoken one, and a question in it is answered
once he and everybody else is quiet. `talk.aloud` holds what he says as soon as it is quiet. `doubts` looks at lines that may ask for nothing to be written
down in other words, since nobody has to say his name for that. What nobody asked him for, such as that the
time is up, he writes in the chat instead of saying it into the meeting.
