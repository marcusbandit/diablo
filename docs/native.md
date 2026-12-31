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
| Japanese | Practice by voice or typing with the pitch drawn, and his words by colour. |
| Reminders | What comes, by day, soonest first, and what waits until he is home. A tap opens one, to cancel it. A new one is asked for in the message box at the foot. |
| Calendar | The month with a mark for every entry and a bar for what lasts days, the days ahead, and the study plan with its credits and the what-if plans beside the real one. A tap on a day shows that day. |
| Groceries | What to buy as a list to tick, what is bought, what he buys often as one tap, and what is at home until it is used up or thrown away. The message box adds, several at once with commas. A tick shows at once and goes back with the reason when the hub refuses it. |
| Welcome | First launch, and again from Settings. Notifications are its last step. |

What `app/` has and this does not yet: Voice, the assistant role and wake words, the floating face,
usage, health and location, the updater, and readings over the kanji in the conversation.

## How it is built

- `native/core`: no Android in it. `hub/` is the client, `engine/` keeps the lines, the outbox and the
  stream, `chat/` turns lines into rows, `room/` reads what the rooms' endpoints answer and does the
  sums behind every graph.
- `native/assist`: the Kotlin of `app/modules/diablo-assist`, compiled from where it lies: the face,
  the recorder and speech to text. The Expo bridge in it is left out.
- `native/phone`: the Kotlin of `app/modules/diablo-phone`, compiled from where it lies: notifications
  and their answers. Its own part is `Listener.kt`, the service that hears the hub while the app is closed.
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

## One of every part

A page is put together from these and draws nothing of its own that one of them already is:

| Part | Where |
|---|---|
| A list, a row, a switch row, a tick row | `Entries`, `Entry` and `flip` in `ui/List.kt` |
| What is said: his line, a bubble, the stripe and name of Diablo or Milim, a quote, a question, an answered one | `chat/Speech.kt` |
| A question with its answers | `AskCard` in `chat/Asks.kt` |
| Tag, meter, number, stepper, banner, fault, working line, question before something is lost | `ui/Parts.kt` |
| Graphs, rings, a bar split in shares, the legend | `ui/Charts.kt` |
| The page itself, its two columns, the tile that leads to it, an empty page | `ui/Page.kt` |
| Buttons, segments, sheets, cards | `ui/Kit.kt` |

`KitTest` fails when a page draws one of these itself.

## Notifications

The hub writes `notify` on `/v1/events` when something is due. `Listener` in `native/phone` is a foreground
service of the kind `remoteMessaging` that keeps that stream open with a ping every four minutes, rings, and
sends the answer given on the notification back to the hub. `Woken` starts it again after a restart or an
update, and `Check` looks every fifteen minutes whether it still runs and rings what was missed. It is on
once he turns notifications on, in the welcome or in Settings, and off again from the same switch.

A command from the hub goes to the first app that claims it. With both apps on one phone and both listening,
a reminder rings in one of them.

The hub sends to a phone only after one has posted its report to `/v1/phone/report`. The Expo app does that
with health and location, which this one does not have yet, so a hub that never met the Expo app rings nowhere.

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
