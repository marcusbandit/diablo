# Meals: calories, nutrients and photos

hub/modules/meals.py keeps what Marcus ate. Every meal carries an estimate of its calories and
nutrients, per food and summed; the app's Meals room (app/app/meals.tsx) shows the day and logs by
text or photo. API: docs/api.md, Panels.

## What is stored

A meal row keeps `kcal` and a JSON `detail`. The detail holds the foods (`items`, each
`{name, grams, kcal, n}` where `n` holds the nutrients), their sum (`nutrients`), `estimated: true`,
the model, `from` (text, items or photo) and the photo's file id when there was one. Nutrients are
protein, carbohydrate, fat, saturated fat, fibre, sugar and salt in grams, and calcium, iron,
potassium and vitamin C in milligrams. All of them are estimates from typical food composition data,
and the data says so; the UI marks nothing.

Meals logged before nutrients keep `nutrients` empty. Nothing rewrites them: the day's sums count
them as meals without nutrients, and Estimate nutrients in the room (act `reestimate`) reads the
meal's text again when he asks. No table changed; the new keys live in the existing JSON column.

## Meal, snack or drink

Every entry has a kind in its detail, `kind`, and who decided it, `kind_by`. The estimate gives both the
numbers and the kind, judged by what the food is together with its calories: a filling latte is still a drink,
candy is a snack, a bowl of ramen is a meal. All three count in the day's calories and nutrients. Only a
real meal counts as having eaten, so `meals.last()`, meal_status, the panel, the desktop card and the spoken
check-in measure from the last one and name later snacks and drinks apart.

- `rule`: the words alone (`meals.judge`), for an entry the model has not judged: one from before kinds, one
  whose estimate failed, or foods confirmed in the app. It holds from the first moment.
- `model`: the estimate, or `meals.sorter`, which runs on the main hub every minute and has the model judge
  whatever only has a rule's kind. That is also how the entries from before kinds were filled in.
- `him`: he said so ("that was a meal", "that was only a snack"), through the `meal_kind` tool, act `kind`, or
  `kind` on `meal_log`. Nothing overrules it, a later edit or re-estimate included.

`meals.usual()` reads when he eats from the real meals of the last 21 days; docs/proactive.md says how the
check-in uses it.

## A meal from a photo

1. The app stores the photo with `POST /v1/files` (the same store chat attachments use, kept 90 days).
2. `POST /v1/meals/photo` shrinks it to 1568 px on the long edge with ffmpeg when it is bigger, and
   asks Claude (Opus at medium effort, `meals.photo_model` and `meals.photo_effort` to change) through
   the claude CLI on the hub's subscription, the way pizza_size looks at menu photos. The prompt asks
   for each food with its weight in grams, judged from the plate, cutlery, cans and hands, its numbers
   and a confidence.
3. The app shows the list in a sheet: name, grams and kcal per food, remove, Add food, and the total.
   Nothing is logged yet.
4. Log meal sends the foods with the item each came from. A food whose name he kept is scaled from
   its numbers per gram, with no model call; a renamed or added one is estimated in one call. The
   same sheet corrects a logged meal later (act `edit`).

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
