# Meals: calories, nutrients and photos

hub/parts/meals/meals.py keeps what the owner ate. Every meal carries an estimate of its calories and
nutrients, per food and summed; the app's Meals room (app/app/meals.tsx) shows a day, a week
or a month and logs by text or photo. API: docs/api.md, Panels.

## What is stored

A meal row keeps `kcal` and a JSON `detail`. The detail holds the foods (`items`, each
`{name, grams, kcal, n}` where `n` holds the nutrients), their sum (`nutrients`), `estimated: true`,
the model, `from` (text, items, photo, product or health) and the photo's file id when there was one. Nutrients are
protein, carbohydrate, fat, saturated fat, fibre, sugar and salt in grams, and calcium, iron,
potassium and vitamin C in milligrams. All of them are estimates from typical food composition data,
and the data says so; the UI marks nothing. A food off a scanned package is the exception: it carries its
`product`, its numbers are the label's, and an entry of only such foods has `estimated: false`
(docs/products.md).

Meals logged before nutrients keep `nutrients` empty. Nothing rewrites them: the day's sums count
them as meals without nutrients, and Estimate nutrients in the room (act `reestimate`) reads the
meal's text again when he asks. No table changed; the new keys live in the existing JSON column.

## Words that are no food

The estimate also says what the words were (`says`): `food`, `talk` or `unsure`. Only `talk`, with no food
found and no calories, is kept out of the log. Zero calories say nothing about it: water, black coffee, tea
and creatine are logged. A line with both food and talk is logged as the food. When the model
is unsure or cannot be reached, the entry is kept in his words without numbers, so a real meal is never lost.

Every way in goes through the same check. Words typed into a meal field go on to Milim as a message
(hub/passon.py; docs/api.md, Words that go on as a chat). `meal_log` answers that nothing was logged. A
corrected or re-estimated entry that names no food keeps what it had and says why.

## The history

`GET /v1/meals/days` (`meals.days`) gives the room a row per day, worked out from the log and the phone's health
records each time, with nothing stored. The rules that keep the numbers honest:

- A day with nothing logged has state `none` and no calories. It is never zero eaten, has no balance and is in no
  average.
- A finished day is `part` when an entry has no calories, when it holds only snacks and drinks, or when it adds up to
  under 800 kcal (`DAY_KCAL_MIN`), which is a log that stopped halfway rather than a day's food. It is drawn, hollow, and
  stays out of every average, mark and estimate. Today is `running` and stays out too.
- Burned is total energy, resting and active. `health.burn` clips the phone's `total_calories` records to the day
  and counts one app's overlapping records once. It believes the app that covers the most of the day, the larger
  when two cover it alike, so one app's long records and another's short ones are never added together. Active
  calories alone are never used.
- A balance needs both sides whole, or both still running with the burn at most two hours old: food eaten since
  then against burning that is not in yet would read as a surplus.
- A nutrient's average counts the days that have it, and carries a `+` when some entry on them lacked it.
- A week in the room is the seven days up to today, so it is never empty on a Monday.

## Creatine

Creatine is counted two ways, both estimates (hub/parts/meals/creatine.py, hub/parts/meals/meals.py).

- The supplement is measured in level scoops, so a dose is stored in ml (table `creatine_doses`) and
  shown as grams: ml times one density, the setting `meals.creatine_g_per_ml`, default 0.6. Change the
  setting once a scoop has been weighed and every day, past ones included, recalculates, because only ml
  is stored. A dose comes from a logged text ("creatine 6.5 ml", "two 5 ml scoops of creatine"): the
  words are read first, and only an amount next to creatine or a scoop counts, so a 250 ml latte is no
  dose. The meal estimate's `creatine_ml` stands in when the words give none and the text names creatine.
  Doses of a day add up. The day's tick (checkins.creatine_done) stays the answer to "taken today". A
  log with no ml ticks the day and adds no dose; `meal_log` tells the voice to ask for the ml, and its
  answer says so when none came. Removing the meal removes its doses.
- The food holds some: every estimated food carries `creatine_g` under its nutrients `n`, the entry
  sums it in `nutrients`, and a day sums it in `today.nutrients`. About 4.5 g per kg of raw red meat, 3.5
  of pork and poultry, 4 of fish, a third less once cooked, near none in plant food, eggs and dairy. It has no
  target. An entry with only creatine in its nutrients still counts as without nutrients.

`meal_status` and the app's Meals room show the day's powder in ml and grams, the food's grams and the
total. The room's `creatine` block and `GET /v1/meals/days` `detail.creatine` are
`{day, ml, doses, supplement_g, food_g, total_g, density, estimated, backfilled}`.

hub/parts/meals/creatinefill.py backfills once, and does nothing twice. `doses(until, recent, recent_doses,
earlier_doses, apply)` gives every day creatine was ticked (the tick log's yes answers, the last answer of a
day deciding) or logged (a meal naming it) a dose as an estimate, `recent` newest days one set of doses,
the earlier ones another, and skips a day that has doses. `food(apply)` has the model read the stored text
and foods of every entry again for its creatine only, in batches, and changes nothing else in them. Both
only look until `apply` is true.

## Targets

`hub/parts/meals/goals.py` is the only place a target is worked out or a day is judged. The app draws its answers and
`meal_status` reads them out, so the room and both voices say the same.

| | Kind | Worked out as |
|---|---|---|
| Calories | range | his average burn of the last 28 finished days less 200 to 500 kcal, never from under 1,500, where the range is at least 100 wide. With fewer than 7 whole burns: 1,700 to 2,000 |
| Protein | floor | 120 g. With a weight on record 1.6 g a kilo, between 90 and 200 g |
| Carbs, fat | range | 45 to 60% and 25 to 40% of the calories |
| Fibre | floor | 35 g |
| Sugar | ceiling | 90 g in 2,000 kcal, scaled to his calories. It counts all sugar, so the limits for free sugars do not fit |
| Salt | ceiling | 5 g |
| Saturated fat | ceiling | 10% of the calories |
| Potassium, calcium, iron, vitamin C | floor | 3,500, 950, 9 and 110 mg |

The sources are named at the top of `goals.py` and linked in the room. All of them are estimates. A target he sets
himself wins: act `target`, stored as `meals.target.<key>` (`meals.target.kcal` also writes the older
`food.target_kcal`). A range is kept as `low-high`. Sending neither number brings the worked out one back.

A day is judged per target: `hit`, `over` or `short` on a finished day, `open` or `room` while today runs, so today is never
missed, and `unknown` when an entry lacks the nutrient and the sum cannot settle it. A `part` or `none` day gets no marks.
What matters most (`focus`) is the main target furthest off as a share of itself. While the day runs, one already over comes
first, then protein until three quarters of it is in.

## The deficit and its pace

`hub/parts/meals/deficit.py` sums the last 28 finished days for the room and `health_status`. Only days whose food and
burn are both whole count, and the answer says how many that was. The pace is the average balance times seven over 7,700
kcal a kilo, an estimate that needs no weight, and `rough` under 14 full days. A waist, a weight and a goal in kilos are
optional (act `body`); a weight from Health Connect counts the same as a typed one. With a goal, `takes` is how long it
lasts at that pace, and null when he is not losing.

## Meal, snack or drink

Every entry has a kind in its detail, `kind`, and who decided it, `kind_by`. The estimate gives both the
numbers and the kind, judged by what the food is together with its calories: a filling latte is still a drink,
candy is a snack, a bowl of ramen is a meal. All three count in the day's calories and nutrients. Only a
real meal counts as having eaten, so `meals.last()`, meal_status, the panel, the desktop card and the spoken
check-in measure from the last one and name later snacks and drinks apart.

- `rule`: the words alone (`entries.judge`), for an entry the model has not judged: one from before kinds, one
  whose estimate failed, or foods confirmed in the app. It holds from the first moment.
- `model`: the estimate, or `meals.sorter`, which runs on the main hub every minute and has the model judge
  whatever only has a rule's kind. That is also how the entries from before kinds were filled in.
- `him`: he said so ("that was a meal", "that was only a snack"), through the `meal_kind` tool, act `kind`, or
  `kind` on `meal_log`. Nothing overrules it, a later edit or re-estimate included.

`meals.usual()` reads when he eats from the real meals of the last 21 days; docs/proactive.md says how the
check-in weighs it with his last meal and when he got up.

## Google Health

The log goes both ways between the hub and Google Health. Google Health shows the nutrition and water other apps
keep in Health Connect on the phone and shares its own there, so Health Connect is the meeting point and the
app's health module carries the records. Code: `hub/parts/meals/mealsync.py` decides, `Meals.kt` in
app/modules/diablo-health writes.

Out:

- `meal_out` holds one row per meal logged here, with a version that rises when what the phone should write
  changes, and stays as `gone` when the meal is removed. The phone posts the last version it wrote to
  `POST /v1/health/meals` and gets the next 200 changes, until none are left. It keeps that version only once
  its records are in, so a change made while it was away, or a write that failed, comes again.
- A meal is a nutrition record with the client record id `diablo-meal-<id>` and the version as its client
  record version. Writing it again replaces it. Starting over from zero is safe, and is what the first run does.
- A value the log does not know is left out of the record, never written as zero. A plain drink whose text
  names one volume ("500 ml water") is a hydration record too, `diablo-water-<id>`.
- A meal type comes from the kind and the hour: snacks and drinks are `snack`; a meal is breakfast from 04:00,
  lunch from 11:00 and dinner from 16:00.

In:

- Nutrition records of other apps come with the rest at `POST /v1/health/records`. Each becomes an entry of its own
  with source `health` and the app's name in `detail.health`, linked by the record's id in `meal_in`. It counts in
  the day's sums and as having eaten. No model sees it, nothing is said and nothing is sent; open panels refresh.
- An edit or a deletion there follows. An entry he corrected here is his from then on and no longer follows. One he
  removed here does not come back, though it stays in the other app: Health Connect lets an app delete only its
  own records.
- A record of one of ours that he deletes in Health Connect leaves the hub's meal alone.
- Records at exactly midnight or over half a day long carry only a date, so they get the hour their meal type
  suggests, or their middle.

No loops: the phone never sends the records it wrote, entries that came in never go out, and a copy of one of
ours under another app's name (same second, name and calories) is left alone.

The same meal logged by hand in both places is kept twice, and both count. `meals.twins` flags an entry from another
app within two hours of one logged here when they share a word or their calories match; the room marks it
Possible duplicate with Keep both and Remove, and `meal_status` names the pair. Nothing is merged or removed for him.

Before the first meal goes either way the whole log is copied to `meals-before-health.json` beside the database.
`GET /v1/health/meals` gives the counts: logged, written, waiting, held by Health Connect, read in, maybe twice.

On the phone he allows nutrition and water once (the Google Health page in the app), and connects Google Health to
Health Connect in Google Health itself. The backfill starts by itself with the first yes.

## A meal from photos

One entry can have several photos, say a main course and a dessert, or the same plate from two sides.
They are looked at together as one meal: different dishes add up, and food that shows in two photos
counts once. Photo logging is part of the meals component and has its own switch on the settings page,
`meals.photos` (on), and a limit, `meals.photo_max` (6, at most 10).

1. In the Meals room he taps Take photo or Choose photos, side by side beside the text field. The camera
   opens at once, and after a shot he can take another, choose more or go on; the photo picker picks
   several. Each photo is shrunk on the phone to 1568 px on its long edge and shown as a thumbnail he can
   remove, with an optional note ("the rice was half").
2. Estimate stores each photo with `POST /v1/files` (the same store chat attachments use, kept 90 days).
   One that fails keeps every photo in the sheet, and trying again sends only the ones the hub lacks.
3. `POST /v1/meals/photo` with `files` and `note` shrinks each to 1568 px with ffmpeg when it is still
   bigger, and asks Claude (Opus at medium effort, `meals.photo_model` and `meals.photo_effort` to
   change) through the claude CLI on the hub's subscription, every photo in one message, the way
   pizza_size looks at menu photos. The prompt asks for each food once with its weight in grams, judged
   from the plate, cutlery, cans and hands, its numbers and a confidence, and trusts his note.
4. The app shows the list in a sheet: the photos, name, grams and kcal per food, remove, Add food, and
   the total. Nothing is logged yet.
5. Log meal sends the foods with the item each came from and every photo id. A food whose name he kept
   is scaled from its numbers per gram, with no model call; a renamed or added one is estimated in one
   call. The same sheet corrects a logged meal later (act `edit`).

An app from before several photos sends `{"file"}` and `photo` with one photo, and the hub takes it as
before.

A test plate took about 8 s on Opus from upload to draft.

## Why an LLM looks at the photo, not SAM 2 and YOLO

A segmentation and detection pipeline was considered: SAM 2 for masks, YOLO or a food detector for
labels, pixel area for portion size. It loses here on every count that matters:

- It needs a GPU to be quick. The desktop box has one but is often off; the hub's Pi and the standby
  would take tens of seconds per photo on the CPU, so the photo log would depend on the desktop being up.
- Detection is the weak part. COCO's classes know broccoli, a sandwich and a pizza but not a
  bolognese or a curry; a food-specific detector still has to be trained and kept up.
- Masks give area, not weight. Depth, density and what is under the sauce decide the grams, and
  the LLM already reasons about those from plate size and cutlery.
- The nutrients still need a model or a food database after the masks, so the pipeline only adds
  a stage in front of the same estimate.

The vision LLM gives names, weights and numbers in one call that runs wherever the hub runs, and
the correction sheet catches what it gets wrong. If photos turn out to be misjudged in a pattern
(portions always too small, say), the cheap next step is a reference in the prompt or a measured
plate size in the settings, not a second model. Segmentation stays an option for the desktop box later,
as an aid that passes measured plate coverage to the same prompt.
