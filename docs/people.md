# People: photos of the people in his life

"Show me a picture of Toby" puts Toby's best few photos in the chat and by the orb, and a tap opens
one full screen. Behind it is an index of the faces in his own photos, built and kept on his own
machines. No cloud face service is ever asked, and nothing of it is in this repo.

## Where the photos come from

- **His pictures**: every folder under the roots in `~/.config/diablo/people.toml` on the photo box,
  `~/Pictures` when it names none, the Webcam folder included. Links into other places are not
  followed, files under 12 KB are skipped, and `exclude` takes glob patterns on the path.
- **Chat**: the pictures he sends the hub, from the app, the browser or Telegram, out of its file
  store (`GET /v1/people/chat-images`, machines only, then `GET /v1/files/{id}`). The index keeps
  its own copy, since the hub drops files after 90 days.
- **His phone's camera roll** is not synced today: a picture from the phone gets in when he sends
  it in a chat.

```toml
roots = ["~/Pictures"]
exclude = ["*/Wallpapers/*"]
chat = true
```

## How it works

`people/` runs on the photo box, the desktop box unless the hub's `people.host` setting names another.
`people/faces.py` finds faces with SCRFD and turns each into 512 numbers with ArcFace, both from
InsightFace's buffalo_l pack, on the CPU through onnxruntime. `people/index.py` keeps photos, faces
and names in one SQLite file. A new face joins the group whose average face is closest when the
cosine is at least 0.42, else it starts a group; after each scan, groups closer than 0.55 are joined,
but two named people never are. `people/sources.py` walks the sources and indexes only what changed.

Everything lives under `~/.local/share/diablo/people` (mode 700): `people.db`, a 160 pixel crop of
every face, copies of chat pictures, the models and the venv. `DIABLO_PEOPLE_DIR` moves it.

## Naming people

Only the owner names people; the assistant never guesses who a face is.

- `people_unnamed` shows the biggest groups with no name, each as one sheet of faces. "That's Toby"
  is `people_name` with the group.
- "This photo is Toby" about a picture he sent is `people_name` with the file. With several faces in
  it, the sheet comes back numbered and he says which. The unnamed group that face was in comes
  along, so one picture can name a whole group.
- A name can carry others: Toby for Tobias. Naming a group with a name already taken joins them.
  `new_name` renames and keeps the old name as another one.

## The hub's tools

All in the `people` pack (hub/parts/people/people.py), reaching the box over ssh like the hands tools:

| Tool | What it does |
|---|---|
| `people_show` | the best photos of a person: big faces, pictures of them alone, newer first |
| `people_list` | everyone with a name, their other names and photo counts |
| `people_unnamed` | groups of faces with no name yet |
| `people_name` | name a group, say a sent picture shows someone, add other names, rename |
| `people_forget` | drop a person (name and faces) or one photo, never the files themselves |

A tool cannot add to a reply by itself, so the pictures it shows are kept in
`~/.local/state/diablo/people-shown.json` and the turn claims them when it ends, the way questions
are claimed. They ride in the reply's `objects` as `image` blocks with a file id, which the app, the
browser and the orb's bubbles already draw. Streamer mode keeps all of it off the desk.

## Running it

- `deploy/people-install.sh` on the photo box: the venv, the models (about 280 MB, once), the
  `diablo-people` command with its completions, and `diablo-people-scan.timer`, which scans every
  hour for at most 45 minutes, niced and capped at two cores and 2 GB.
- `diablo-people status`, `scan`, `people`, `show <name>`, `unnamed`, `group <id>`, `name <id> <name>`,
  `alias`, `rename`, `photo-is`, `forget-person`, `forget-photo`. Each prints one JSON line.
- A picture takes about half a second, so a first scan of several thousand runs about an hour.
