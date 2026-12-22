# Timed visuals

A visual that builds up on the owner's screen is one JSON document. The brain writes it in one
`show_timeline` call: the items in the order they appear, each with a start time in milliseconds
and a kind. The hub checks it (`hub/parts/desktop/timeline.py`, `validate`), lays every item out at once on the
focused monitor (`plan`), and sends it as one marks beat whose pieces each carry their own start
time. The overlay (`presence/Marks.qml`) draws each piece at its time, so the order on screen is
the order in the document, never the order the model happened to write things in.

`show_on_screen`, `draw_diagram` and `emit_object` are unchanged. `draw_diagram` stays for boxes and
arrows paced by the lines he says; a timeline has its own clock.

## The document

```json
{"title": "...", "direction": "right", "hold": 20, "items": [ ... ]}
```

Only `items` is required. A bare list of items is the same as `{"items": [...]}`.

| Field | Default | Meaning |
|---|---|---|
| `items` | | 1 to 24 items, in the order they appear |
| `title` | none | written above the visual, at most 60 characters |
| `direction` | `right` | `right` puts each run in a row, `down` in a column |
| `hold` | 20 | seconds it stays after the last item, 1 to 60 |

## Items

Every item takes `at` and `kind`, and may take `id`.

| Field | Default | Meaning |
|---|---|---|
| `at` | 600 ms after the item above, 0 for the first | ms from the start, 0 to 60000, never earlier than the item above |
| `kind` | `card` | one of the kinds below |
| `id` | its place in the list, from 1 | a short name for `near`, `from` and `to` |

| Kind | Fields | Drawn as |
|---|---|---|
| `card` | `title` (40), `text` (140), at least one | a hand-drawn box, the title large and the text under it |
| `step` | `text` (140), `title` (40) | a card with its number in a ring; steps are numbered in order |
| `bar` | `text` (28), `value`, `max`, `unit` (8) | one bar of a chart; bars next to each other form one chart, scaled to its largest `value` or `max` |
| `label` | `text` (60), `near` | a short hand-written note under the card, step or bar in `near`, else under the nearest one above it |
| `connector` | `from`, `to`, `text` (28) | an arrow between two cards, steps or bars, by default from the one above it to the one below it |

A card or step with no title and a text of 40 characters or fewer shows the text large.

## Layout

Cards, steps and each run of bars are placed in order along `direction`. A run of one kind stays
on one line, and a new kind starts the next line unless a connector joins the two. A line that
does not fit the monitor shrinks a little first and wraps only after that. Everything sits in
about 70% of the focused monitor, centered, and shrinks together when it must.

## What is refused

`validate` returns the cleaned document, or one sentence that names the item and the field:

- `item 3 (bar): value must be a number, 0 or more`
- `item 2 (card) starts at 100 ms, before the item above it at 900 ms; list items in the order they appear`
- `item 1 (card): unknown field "start"; a card takes at, kind, id, title, text`
- `item 5 (connector): to "db" names no item`
- `30 items, at most 24; split it into two visuals`

Unknown fields are refused rather than ignored, so a misspelled `at` is caught instead of silently
falling back to the default.

## Worked example

Four steps joined by arrows, a bar chart of where the time goes, a note on the biggest bar, then a
card with the conclusion:

```json
{
  "title": "Where a spoken answer spends its time",
  "items": [
    {"at": 0, "kind": "step", "id": "hear", "text": "Hear the question"},
    {"at": 500, "kind": "connector"},
    {"at": 900, "kind": "step", "id": "words", "text": "Turn it into words"},
    {"at": 1400, "kind": "connector"},
    {"at": 1800, "kind": "step", "id": "think", "text": "Think of the answer"},
    {"at": 2300, "kind": "connector"},
    {"at": 2700, "kind": "step", "id": "say", "text": "Say it out loud"},
    {"at": 3600, "kind": "bar", "id": "b1", "text": "Listening", "value": 900, "unit": "ms"},
    {"at": 3900, "kind": "bar", "id": "b2", "text": "Whisper", "value": 180, "unit": "ms"},
    {"at": 4200, "kind": "bar", "id": "b3", "text": "Thinking", "value": 1400, "unit": "ms"},
    {"at": 4500, "kind": "bar", "id": "b4", "text": "First word heard", "value": 350, "unit": "ms"},
    {"at": 5200, "kind": "label", "near": "b3", "text": "Thinking is most of the wait"},
    {"at": 5800, "kind": "card", "title": "Quickest win",
     "text": "Start speaking the first sentence while the rest of the answer is still being written."}
  ]
}
```

The steps come in one by one along the top, each arrow drawn before the step it points to, the
bars grow one after another under them, the note is written under Thinking, and the card lands
last. It stays 20 s after the card. The same document is `timeline.SAMPLE`;
`scripts/presence-shots.sh timeline-early timeline-mid timeline-all` draws it at 1.2 s, 4.4 s and
after the last item.
