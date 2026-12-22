# Artifacts

An artifact is something Diablo makes that the owner keeps: a web page with something to click, a
document, a drawing, a chart, a table or a file of code. It has an id, a title, a kind and versions, opens
beside the chat in the web app and can be changed for as long as it lives. A quick answer to look at once
stays an `emit_object` card in the reply.

## Kinds

| Kind | Content |
|---|---|
| `html` | one whole page, its css and scripts inside, at most 1 MB like every kind |
| `markdown` | a document |
| `svg` | one `<svg>` element |
| `chart` | JSON: `type` (`line`, `area`, `bar`, `pie`), `labels`, `series` of `{name, values}` with a number or null for each label, and an optional `unit` |
| `table` | CSV with a header row |
| `code` | one file, with its language in `lang` |

## Nothing is lost

They live in the hub's database (`artifacts`, `artifact_versions`), not in the file store, so the 90 day
cleanup of uploads never touches them.

- Every change to the content is a new version. Triggers in the database refuse to change or delete a version,
  and refuse to delete an artifact, so no code path can.
- Restoring an old version adds it again as the newest.
- Deleting only marks the artifact. It leaves the list and can be brought back whole.
- An update names the version it was made from. When a newer one was saved meanwhile it is refused with a 409, or
  with words that start with `refused` for the brain, and nothing changes.

The standby mirrors them with the rest of the database. While it serves it takes writes too, and hands every
artifact it changed back in `POST /v1/standby/replay`. The primary skips a version it already has. When both boxes
saved a version under the same number, the standby's goes in under the next one, so both stay. The newer title, pin and
delete mark win.

## The brain's side

The tools are `artifact_create`, `artifact_update`, `artifact_read`, `artifact_find`, `artifact_show` and
`artifact_change` (hub/artifacts.py). They load with the `artifacts` pack. A call from a Claude session goes through
`POST /v1/artifacts/tool`, so the hub makes the change and tells the apps; with the hub away it goes straight
to the database.

An artifact a turn made, changed or showed goes with its reply as an `artifact` block (docs/api.md, Block kinds). Its
`title`, `version` and `facts` are the fields the older build card has, so an app that knows nothing about artifacts still
draws a card.

On a turn from the locked desk only `artifact_create` runs. In streamer mode the reading tools are refused at the desk.

The part is the `artifacts` component; `components.artifacts` off takes its tools away and keeps everything stored.
