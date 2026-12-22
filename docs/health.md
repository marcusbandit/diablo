# Health

The Diablo app on his phone reads Health Connect and sends what it reads to the hub in two shapes. The meal log is the one thing it also writes there
(docs/meals.md, Google Health).
Code: `hub/parts/health/health.py` (the daily activity report, `health_status`, the panel),
`hub/parts/health/healthdata.py` (the records, `health_query`), `hub/parts/health/store.py` (`activity` and
`health_records`). The endpoints are in docs/api.md.

- `POST /v1/activity`: today's totals (burned, active, steps, exercise), one report per day,
  as before. It may carry `kinds`.
- `POST /v1/health/records`: every Health Connect record, one per row, as described here.

A day runs from 04:00 on the phone, the same as the meal log. The phone's zone is the `tz` of its
last activity report, else the `time.tz` of its last phone report, else the hub's own.

## The envelope

```json
{"records": [...], "deleted": ["<record id>"], "kinds": ["sleep", "weight"]}
```

- `records`: at most 1000 a request. Each is upserted by `id`.
- `deleted`: at most 1000 Health Connect ids. Ids are unique across kinds, so a deletion removes the
  record whatever its kind.
  An id in both lists was deleted and written again, and the record wins.
- `kinds`: optional, every kind the phone may read right now. It is stored with the time it came
  (setting `health.kinds`), and the activity report's own `kinds` updates the same setting. A kind
  missing from the newest list is answered as not shared.
- The body is at most 6 MB. A body that is not an object, lists that are not lists or too many
  items is a 400 (413 for size). The answer is `{"ok": true, "stored", "deleted", "skipped"}`.

## A record

```json
{"kind": "weight", "id": "abc", "start": 1773120600, "end": 1773120600, "off": 3600, "origin": "com.example.scale", "kg": 80.2}
```

- `kind`: one of the kinds below. Any other kind is skipped and counted in `skipped`.
- `id`: Health Connect's record id, at most 128 characters.
- `start`, `end`: Unix seconds, `end` at or after `start`. A reading at one moment has `end` equal
  to `start`.
- `off`: optional, the zone offset of `start` in seconds. Clock times are shown in it.
- `origin`: optional, the package name of the app that wrote the record, at most 100 characters.
- Every other key is a field of the kind. Fields are kept as sent after a generic clean: strings of
  at most 300 characters, finite numbers, booleans, null, lists (at most 6000 items) and objects,
  nested at most four deep. Anything else is dropped. A `route` keeps its first 600 points.

The hub keeps a record for `health.keep_days` (400) days after its `end`, pruned on every write. Every nutrition
record also becomes an entry in the meal log, which is kept. The phone leaves out the records it wrote itself.

## Kinds

Units are fixed by the phone.

Totals over an interval, summed per day:

| kind | fields |
|---|---|
| `steps` | `count` |
| `distance` | `m` |
| `floors` | `floors` |
| `elevation` | `m` |
| `active_calories` | `kcal` |
| `total_calories` | `kcal` |
| `wheelchair_pushes` | `count` |
| `hydration` | `l` |

Sessions:

| kind | fields |
|---|---|
| `exercise` | `type` (a name like `running`), `title`?, `notes`?, `segments`?: `[{type, start, end, reps}]`, `laps`?: `[{start, end, m}]`, `route`?: `[[t, lat, lon, alt or null], ...]` (600 points at most), `route_status`?: `ok`, `consent` or `none` |
| `planned_exercise` | `type`, `title`?, `notes`?, `minutes`?; `start` is the planned start |
| `sleep` | `title`?, `notes`?, `stages`: `[{stage, start, end}]`, stage one of `awake`, `sleeping`, `out_of_bed`, `light`, `deep`, `rem`, `awake_in_bed`, `unknown` |
| `mindfulness` | `type` (`meditation`, `breathing`, `music`, `movement`, `unguided`, `unknown`), `title`?, `notes`? |

Series, with `samples: [[t, value], ...]`:

| kind | value |
|---|---|
| `heart_rate` | bpm |
| `speed` | m/s |
| `power` | W |
| `steps_cadence` | steps a minute |
| `cycling_cadence` | rpm |
| `skin_temperature` | change from baseline in °C; also `baseline`? in °C |

Single readings:

| kind | fields |
|---|---|
| `resting_heart_rate` | `bpm` |
| `hrv` | `ms` (RMSSD) |
| `spo2` | `pct` |
| `respiratory_rate` | `rpm` |
| `body_temperature` | `c`, `location`? |
| `basal_body_temperature` | `c`, `location`? |
| `weight` | `kg` |
| `height` | `m` |
| `body_fat` | `pct` |
| `lean_mass` | `kg` |
| `bone_mass` | `kg` |
| `body_water` | `kg` |
| `bmr` | `kcal_day` |
| `vo2_max` | `ml_kg_min`, `method`? |
| `blood_pressure` | `sys`, `dia` (mmHg), `position`?, `location`? |
| `blood_glucose` | `mmol_l`, `specimen`?, `meal`?, `relation`? |

Food:

| kind | fields |
|---|---|
| `nutrition` | `name`?, `meal`?, `nutrients`: `{key: number}`, where `energy_kcal` is kcal and every other key ends in `_g` and is grams (`protein_g`, `carbs_g`, `fat_g`, `saturated_fat_g`, `sugar_g`, `fiber_g`, `sodium_g`, `caffeine_g`, `vitamin_c_g` and so on) |

Cycle tracking:

| kind | fields |
|---|---|
| `menstruation_period` | none |
| `menstruation_flow` | `flow`: `light`, `medium`, `heavy`, `spotting` or `unknown` |
| `intermenstrual_bleeding` | none |
| `cervical_mucus` | `appearance`?, `sensation`? |
| `ovulation_test` | `result`? |
| `sexual_activity` | `protection`? |

A new kind goes in `KINDS` in `hub/parts/health/healthdata.py` with its style, name and field, and in
this table.

## What the brain hears

`health_status` keeps today's totals from the activity report, except total calories: those come from the
`total_calories` records of the app that covers the most of the day when they reach about as far as the
report or further (`health.burn`, the same number the Meals room draws). It adds one line on the last sleep and
one naming the kinds `health_query` has data for. It also gives the average deficit over the full days of the last four
weeks with the estimated pace, his goal, weight and waist when he entered them, all from `hub/parts/meals/deficit.py`
(docs/meals.md), and calls today's own numbers so far. A weight or waist typed in the Meals room is a record like the
phone's, with origin `hand`; `waist` exists only that way. The last sleep is the longest that ended in the
last 36 hours, with shorter ones from the last 24 hours as naps; an older one says how many days
ago it ended.

`health_query` takes `type` (a kind, a plain name such as "heart rate", "water" or "blood
pressure", or "cycle" for every cycle kind), `days` (calendar days ending today, default 1, at most
400), `since` and `until` (dates) and `detail`. Each answer starts with the kind, the range and when
the phone last synced it.

- Sessions: newest first, 10 at most (30 with `detail`). Sleep gives stage totals and, over more than
  a day, the average night and the average bed and wake times. Exercise gives distance from its laps
  or the distance records inside it, and whether a route was recorded. Planned exercise reaches 30
  days ahead when the range ends today.
- Totals: the total and per-day sums with a daily average. When two apps wrote the same kind on a
  day, the app with the larger total counts, so a phone and a watch are not added together.
- Readings: the latest with its time, and over several readings min, max, average and the change
  from the first. Weight also in pounds, glucose also in mg/dl.
- Series: min, average and max, the latest sample, and per-day averages. Heart rate gives a resting
  estimate from its lowest tenth only when no resting heart rate was recorded.
- Nutrition: energy, protein, carbs and fat per day and the number of meals; `detail` lists every
  nutrient and every meal.
- Cycle: the dated events, newest first.

A range with no data says nothing was recorded and names the newest record. A kind missing from
the phone's newest `kinds` says it is not shared. Stored data that does not fit its kind is skipped,
never raised.
