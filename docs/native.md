# The native Android app

`native/` is Diablo's phone app written again in Kotlin and Jetpack Compose (#1122), on the same hub.
It installs beside the Expo app in `app/` as `com.marcusrosado.diablo.droid`, under the name Diablo
native, so the two can be compared on one phone. `app/` stays the released app until this one can do
everything it does.

## What is in it

| Page | For |
|---|---|
| Home | The conversation: messages as they are written, cards, questions, files, voice in. Narrow, the overview is the drawer; from 600 dp, or half folded, it stands beside or above the talk. |
| Overview | The first ask with its answers, then today's food against today's burn, the week's training, the words, reminders and work. |
| Meals | What was eaten against what was burned, for the day and the last seven. The hub's fixed calorie goal is never shown or used. A day without food is empty, not zero, and a day with a part of its food or burn is faint and gets no verdict. Under it the day's clock, each meal as a bar of its macros, the nutrients to reach and the ones to stay under, and the pace. Log by words, photo, barcode or label. Words that are no food go to the talk as a message to Milim. |
| Workout | The body coloured by the sets of the last seven days, today's plan, sets a week, and the best set over time. Each set is logged with its own reps. A tap on a muscle group narrows every graph to it. |
| Japanese | Practice by voice or typing with the pitch drawn, and his words by colour. A word he meets for the first time is taught under the next question: its reading, meaning, pitch, what to remember it by and two examples. Any other answered word shows one, the rest of either stand behind a tap, and a word's card has them all. Each can be played, and played slower. |
| Welcome | First launch, and again from Settings. |

What `app/` has and this does not yet: Voice, the assistant role and wake words, the floating face,
notifications, reminders and tasks as pages, groceries, calendar, usage, health and location, the
updater, and readings over the kanji in the conversation.

## How it is built

- `native/wire`: `HubProof.kt` of `app/modules/diablo-wire`, compiled from where it lies: a hub on plain http proves
  itself before anything goes to it.
- `native/core`: no Android in it. `hub/` is the client, `engine/` keeps the lines, the outbox and the
  stream, `chat/` turns lines into rows, `room/` reads what the rooms' endpoints answer and does the
  sums behind every graph.
- `native/assist`: the Kotlin of `app/modules/diablo-assist`, compiled from where it lies: the face,
  the recorder and speech to text. The Expo bridge in it is left out.
- `native/app`: the screens. `ui/Kit.kt` is the Material 3 Expressive parts every page is made of,
  `ui/Look.kt` the theme, `ui/Charts.kt` the graphs, `ui/Shell.kt` the two slots that every posture
  arranges, `ui/Fold.kt` the hinge.

## One composer

`ui/Composer.kt` is the only place he types to Diablo: the add menu, the text, the microphone, and send
or stop, always in that order. The conversation (`chat/ChatComposer.kt`), the food log
(`meals/MealComposer.kt`) and practice (`japanese/Japanese.kt`) hand it their words and what their add
menu holds; none of them draws anything of its own. Everything else that takes text is a `Field`, or a
`Cell` inside a row, from `ui/Field.kt`. `KitTest` fails when a text field is made anywhere else.

Look for a part in Material 3 before drawing one. Colours come from the phone's own dark scheme through
`Tint`; only what carries a meaning, such as a muscle group or a verdict, has a fixed colour.

A page is written once. `RoomPage` puts its two columns beside or under each other by width, and `Shell`
slides the talk and the page to their halves when the phone bends, so nothing crosses the hinge.

## Practice text

`japanese/Painted.kt` draws every Japanese text of practice: the hub's `paint` (docs/api.md) gives the readings
and the colour of each word, and the app works out neither. A text without paint is drawn plain, as an older hub sends it. Whatever
the hub leaves empty while a question is open stays off the screen.
A clip of a word or an example goes through `Voice.clip`, the same player as the pitch recordings.
`CouldNot` says beside it when it could not be played, until the next clip starts or the text leaves the screen.

## Build, test, look

    native/scripts/build.sh            debug APK
    native/scripts/build.sh release    minified APK
    native/scripts/build.sh test       every test
    native/scripts/run.sh              build, install and open it on the emulator
    native/scripts/run.sh release      the same with the minified APK

The tests run unminified code. Start the release build once before it goes to a phone: what R8 strips
shows only there.

The page tests run the real screens against a hub inside the test, with invented data, in five shapes:
folded, sideways, open, half open like a book and half open like a table. With `DIABLO_SHOTS=<folder>`
they also save a picture of each. The `native` workflow keeps those pictures and a release APK for a week.
That APK is signed with the runner's own key, so it does not update one built elsewhere.

To pair: `/pair` in the conversation gives a code; type it, or open
`diablo-native://pair?host=<hub>&code=<code>`.
