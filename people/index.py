"""The people index: photos, the faces found in them, and who those faces are.

Everything lives in one folder on the box that holds the photos (people.db, a small crop of every face,
copies of the pictures that came through chat): DIABLO_PEOPLE_DIR, else ~/.local/share/diablo/people.
Nothing in it leaves the machines it runs on, and nothing in the repo points at a real person.

Faces join the person or unnamed group whose average face is closest, when it is close enough; otherwise
they start a group of their own. Groups are people once Marcus names them. A name can carry other names
(Toby for Tobias), and naming a group with a name that is already taken joins the two.
"""

import difflib
import hashlib
import io
import os
import sqlite3
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import faces as facelib

JOIN = 0.42
MERGE = 0.55
WORK_SIDE = 1600
CROP_PX = 160
SHOW_SIDE = 1600
CHAT_SIDE = 2048
TILE = 128

SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    id TEXT PRIMARY KEY, source TEXT, ref TEXT, path TEXT, width INTEGER, height INTEGER,
    taken REAL, indexed REAL, faces INTEGER DEFAULT 0, error TEXT, forgotten INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS refs (
    source TEXT, ref TEXT, mtime REAL, size INTEGER, photo TEXT, PRIMARY KEY (source, ref)
);
CREATE TABLE IF NOT EXISTS faces (
    id INTEGER PRIMARY KEY, photo TEXT, x1 REAL, y1 REAL, x2 REAL, y2 REAL, score REAL, px REAL,
    vector BLOB, cluster INTEGER, pinned INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS faces_cluster ON faces (cluster);
CREATE INDEX IF NOT EXISTS faces_photo ON faces (photo);
CREATE TABLE IF NOT EXISTS clusters (id INTEGER PRIMARY KEY, name TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS aliases (key TEXT PRIMARY KEY, alias TEXT, cluster INTEGER);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class Unknown(LookupError):
    def __init__(self, name, close=()):
        super().__init__(name)
        self.name = name
        self.close = list(close)


def home():
    base = os.environ.get("DIABLO_PEOPLE_DIR")
    if base:
        return Path(base)
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "diablo" / "people"


def key(name):
    return " ".join(str(name or "").split()).casefold()


def tidy(name):
    return " ".join(str(name or "").split())[:80]


def heic_ready():
    """Lets Pillow open the iPhone's HEIC pictures, when pillow-heif is installed."""
    try:
        from pillow_heif import register_heif_opener
    except ImportError:
        return
    register_heif_opener()


def photo_id(data):
    return hashlib.sha1(data).hexdigest()[:20]


def opened(data):
    """The picture upright, decoded at about the size the index works at."""
    image = Image.open(io.BytesIO(data))
    if image.format == "JPEG":
        image.draft("RGB", (WORK_SIDE, WORK_SIDE))
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((WORK_SIDE, WORK_SIDE))
    return image


def taken_of(data, fallback):
    try:
        exif = Image.open(io.BytesIO(data)).getexif()
        stamp = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        if stamp:
            return time.mktime(time.strptime(str(stamp).strip()[:19], "%Y:%m:%d %H:%M:%S"))
    except (OSError, ValueError, OverflowError, AttributeError):
        pass
    return float(fallback or 0)


def jpeg(image, side, quality=86):
    image = image.convert("RGB")
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


class Index:
    def __init__(self, folder=None, models=None):
        self.folder = Path(folder) if folder else home()
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "faces").mkdir(exist_ok=True)
        (self.folder / "chat").mkdir(exist_ok=True)
        self.db = sqlite3.connect(self.folder / "people.db", timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.models = models if models is not None else facelib.Models(self.folder / "models")
        self._centroids = None
        self._version = None
        heic_ready()

    def close(self):
        self.db.close()

    def meta(self, name, default=""):
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (name,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, name, value):
        self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (name, str(value)))
        self.db.commit()

    def crop_path(self, face_id):
        return self.folder / "faces" / f"{face_id}.jpg"

    def vectors(self, rows):
        return np.stack([np.frombuffer(row["vector"], dtype=np.float32) for row in rows]) if rows else np.zeros((0, 512), np.float32)

    def centroids(self):
        """{cluster: unit average face}, kept while a scan runs and rebuilt after any change, its own or
        one another process made, such as a name or a forget from the hub."""
        version = self.db.execute("PRAGMA data_version").fetchone()[0]
        if version != self._version:
            self._version, self._centroids = version, None
        if self._centroids is None:
            sums = {}
            for row in self.db.execute("SELECT cluster, vector FROM faces WHERE cluster IS NOT NULL"):
                vector = np.frombuffer(row["vector"], dtype=np.float32)
                sums[row["cluster"]] = sums.get(row["cluster"], 0) + vector
            self._centroids = {cluster: facelib.unit(total) for cluster, total in sums.items()}
        return self._centroids

    def changed(self):
        self._centroids = None

    def nearest(self, vector):
        cents = self.centroids()
        if not cents:
            return None, 0.0
        ids = list(cents)
        sims = np.stack([cents[i] for i in ids]) @ vector
        best = int(np.argmax(sims))
        return ids[best], float(sims[best])

    def new_cluster(self, name=None):
        now = time.time()
        cursor = self.db.execute("INSERT INTO clusters (name, created, updated) VALUES (?, ?, ?)", (name, now, now))
        return cursor.lastrowid

    def seen(self, source, ref, mtime=None, size=None):
        """Whether this file was indexed already and has not changed since; without a time and size,
        whether it was indexed at all."""
        row = self.db.execute("SELECT mtime, size, photo FROM refs WHERE source = ? AND ref = ?", (source, ref)).fetchone()
        if row is None or mtime is None:
            return row is not None
        return abs(float(row["mtime"]) - float(mtime)) < 1e-6 and int(row["size"]) == int(size)

    def add(self, data, source, ref, path="", mtime=0.0, keep_copy=False):
        """Indexes one picture. Returns (photo id, the new face ids); a picture known before, or one he
        asked to forget, gets no new faces."""
        pid = photo_id(data)
        self.db.execute("INSERT OR REPLACE INTO refs (source, ref, mtime, size, photo) VALUES (?, ?, ?, ?, ?)",
                        (source, ref, float(mtime or 0), len(data), pid))
        known = self.db.execute("SELECT forgotten FROM photos WHERE id = ?", (pid,)).fetchone()
        if known is not None:
            if not known["forgotten"] and source == "pictures":
                self.db.execute("UPDATE photos SET path = ? WHERE id = ? AND source = 'pictures'", (path, pid))
            self.db.commit()
            return pid, []
        try:
            image = opened(data)
        except Exception as error:
            self.db.execute("INSERT INTO photos (id, source, ref, path, indexed, error) VALUES (?, ?, ?, ?, ?, ?)",
                            (pid, source, ref, path, time.time(), type(error).__name__))
            self.db.commit()
            return pid, []
        if keep_copy:
            path = str(self.folder / "chat" / f"{pid}.jpg")
            Path(path).write_bytes(jpeg(image, CHAT_SIDE, 90))
        found = facelib.faces_in(image, self.models)
        self.db.execute("INSERT INTO photos (id, source, ref, path, width, height, taken, indexed, faces) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (pid, source, ref, path, image.width, image.height, taken_of(data, mtime), time.time(), len(found)))
        new = []
        for face in found:
            cluster, sim = self.nearest(face.vector)
            if cluster is not None and self.db.execute("SELECT 1 FROM clusters WHERE id = ?", (cluster,)).fetchone() is None:
                self.changed()
                cluster, sim = self.nearest(face.vector)
            if cluster is None or sim < JOIN:
                cluster = self.new_cluster()
            x1, y1, x2, y2 = face.box
            cursor = self.db.execute(
                "INSERT INTO faces (photo, x1, y1, x2, y2, score, px, vector, cluster) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (pid, x1 / image.width, y1 / image.height, x2 / image.width, y2 / image.height, face.score, face.width,
                 face.vector.astype(np.float32).tobytes(), cluster))
            self.save_crop(cursor.lastrowid, image, face.box)
            new.append(cursor.lastrowid)
            cents = self.centroids()
            members = self.db.execute("SELECT COUNT(*) FROM faces WHERE cluster = ?", (cluster,)).fetchone()[0]
            old = cents.get(cluster)
            cents[cluster] = facelib.unit(face.vector if old is None else old * (members - 1) + face.vector)
        self.db.commit()
        return pid, new

    def failed(self, source, ref, mtime, size, error):
        """A picture that could not be indexed: kept as seen until it changes, so it never stops a scan."""
        self.db.rollback()
        self.db.execute("INSERT OR REPLACE INTO refs (source, ref, mtime, size, photo) VALUES (?, ?, ?, ?, ?)",
                        (source, ref, float(mtime or 0), int(size or 0), ""))
        self.db.commit()
        self.changed()

    def save_crop(self, face_id, image, box):
        x1, y1, x2, y2 = box
        pad = 0.25 * max(x2 - x1, y2 - y1)
        side = max(x2 - x1, y2 - y1) + 2 * pad
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        crop = image.crop((int(cx - side / 2), int(cy - side / 2), int(cx + side / 2), int(cy + side / 2)))
        crop.resize((CROP_PX, CROP_PX), Image.BILINEAR).save(self.crop_path(face_id), "JPEG", quality=85)

    def merge_close(self, block=1024, passes=20):
        """Joins every unnamed group into the group, named or not, whose average face is close enough.
        Two named people are never joined. Each pass compares every group once, in blocks so memory
        stays small, and joins the closest pairs it found; a group joins once a pass. The number joined."""
        joined = 0
        for _ in range(passes):
            cents = self.centroids()
            named = {row["id"] for row in self.db.execute("SELECT id FROM clusters WHERE name IS NOT NULL")}
            ids = list(cents)
            if len(ids) < 2:
                break
            matrix = np.stack([cents[i] for i in ids]).astype(np.float32)
            pairs = []
            for first in range(0, len(ids), block):
                sims = matrix[first:first + block] @ matrix.T
                rows, cols = np.nonzero(sims >= MERGE)
                for r, c in zip(rows, cols):
                    a, b = first + int(r), int(c)
                    if a < b and not (ids[a] in named and ids[b] in named):
                        pairs.append((float(sims[r, c]), ids[a], ids[b]))
            touched, merged = set(), 0
            for _, a, b in sorted(pairs, reverse=True):
                if a in touched or b in touched:
                    continue
                keep, gone = (b, a) if a not in named else (a, b)
                self.move(gone, keep, commit=False)
                touched.update((a, b))
                merged += 1
            self.db.commit()
            self.changed()
            joined += merged
            if not merged:
                break
        return joined

    def move(self, gone, keep, commit=True):
        self.db.execute("UPDATE faces SET cluster = ? WHERE cluster = ?", (keep, gone))
        self.db.execute("UPDATE aliases SET cluster = ? WHERE cluster = ?", (keep, gone))
        self.db.execute("DELETE FROM clusters WHERE id = ?", (gone,))
        self.db.execute("UPDATE clusters SET updated = ? WHERE id = ?", (time.time(), keep))
        if commit:
            self.db.commit()
            self.changed()

    def drop_empty(self):
        self.db.execute("DELETE FROM clusters WHERE id NOT IN (SELECT DISTINCT cluster FROM faces WHERE cluster IS NOT NULL)")
        self.db.execute("DELETE FROM aliases WHERE cluster NOT IN (SELECT id FROM clusters)")
        self.db.commit()

    def person(self, name):
        """The cluster id of a name or one of its other names. Raises Unknown with the close names."""
        wanted = key(name)
        row = self.db.execute("SELECT cluster FROM aliases WHERE key = ?", (wanted,)).fetchone()
        if row:
            return row["cluster"]
        for row in self.db.execute("SELECT id, name FROM clusters WHERE name IS NOT NULL"):
            if key(row["name"]) == wanted:
                return row["id"]
        names = [row["name"] for row in self.db.execute("SELECT name FROM clusters WHERE name IS NOT NULL")]
        names += [row["alias"] for row in self.db.execute("SELECT alias FROM aliases")]
        def likeness(known):
            return max(difflib.SequenceMatcher(None, wanted, part).ratio() for part in [known, *known.split()])

        scored = sorted(((likeness(key(n)), n) for n in dict.fromkeys(names)), reverse=True)
        raise Unknown(name, [n for score, n in scored if score >= 0.6][:3])

    def described(self, cluster):
        row = self.db.execute("SELECT id, name FROM clusters WHERE id = ?", (cluster,)).fetchone()
        if row is None:
            return None
        counts = self.db.execute("SELECT COUNT(*) AS faces, COUNT(DISTINCT faces.photo) AS photos FROM faces "
                                 "JOIN photos ON photos.id = faces.photo WHERE cluster = ? AND forgotten = 0", (cluster,)).fetchone()
        aliases = [r["alias"] for r in self.db.execute("SELECT alias FROM aliases WHERE cluster = ? ORDER BY alias", (cluster,))]
        return {"id": row["id"], "name": row["name"], "aliases": aliases, "faces": counts["faces"], "photos": counts["photos"]}

    def add_aliases(self, cluster, aliases):
        name = (self.db.execute("SELECT name FROM clusters WHERE id = ?", (cluster,)).fetchone() or {"name": ""})["name"]
        for alias in aliases or ():
            alias = tidy(alias)
            if not alias or key(alias) == key(name):
                continue
            taken = self.db.execute("SELECT cluster FROM aliases WHERE key = ?", (key(alias),)).fetchone()
            other = next((r["id"] for r in self.db.execute("SELECT id, name FROM clusters WHERE name IS NOT NULL AND id != ?", (cluster,))
                          if key(r["name"]) == key(alias)), None)
            if other is not None or (taken and taken["cluster"] != cluster):
                raise ValueError(f"{alias} is already someone else's name")
            self.db.execute("INSERT OR REPLACE INTO aliases (key, alias, cluster) VALUES (?, ?, ?)", (key(alias), alias, cluster))
        self.db.commit()

    def name(self, cluster, name, aliases=()):
        """Names a group. A name already taken by another person joins this group into theirs. The person."""
        name = tidy(name)
        if not name:
            raise ValueError("a person needs a name")
        if self.db.execute("SELECT 1 FROM clusters WHERE id = ?", (cluster,)).fetchone() is None:
            raise LookupError(f"no group {cluster}")
        try:
            existing = self.person(name)
        except Unknown:
            existing = None
        current = self.db.execute("SELECT name FROM clusters WHERE id = ?", (cluster,)).fetchone()["name"]
        if current and existing != cluster:
            raise ValueError(f"that group is {current} already; rename them with a new name instead")
        if existing is not None and existing != cluster:
            self.move(cluster, existing)
            cluster = existing
        elif existing is None:
            self.db.execute("UPDATE clusters SET name = ?, updated = ? WHERE id = ?", (name, time.time(), cluster))
            self.db.commit()
        self.add_aliases(cluster, aliases)
        return self.described(cluster)

    def rename(self, name, new_name):
        cluster = self.person(name)
        new_name = tidy(new_name)
        try:
            other = self.person(new_name)
        except Unknown:
            other = None
        if other is not None and other != cluster:
            raise ValueError(f"{new_name} is already someone else")
        old = self.db.execute("SELECT name FROM clusters WHERE id = ?", (cluster,)).fetchone()["name"]
        self.db.execute("DELETE FROM aliases WHERE key = ?", (key(new_name),))
        self.db.execute("INSERT OR REPLACE INTO aliases (key, alias, cluster) VALUES (?, ?, ?)", (key(old), old, cluster))
        self.db.execute("UPDATE clusters SET name = ?, updated = ? WHERE id = ?", (new_name, time.time(), cluster))
        self.db.commit()
        return self.described(cluster)

    def drop_alias(self, alias):
        gone = self.db.execute("DELETE FROM aliases WHERE key = ?", (key(alias),)).rowcount
        self.db.commit()
        return gone

    def photo_is(self, data, name, source, ref, face=None, aliases=(), taken=0.0):
        """He says a picture shows this person. Indexes it if it is new, then gives the person the face:
        the only one, the numbered one he picked, or the one that already looks most like them.
        The unnamed group that face was in comes along. Returns {"person"} or, when it cannot tell which
        face he means, {"ask": faces}."""
        pid, _ = self.add(data, source, ref, mtime=taken, keep_copy=source != "pictures")
        rows = self.faces_of_photo(pid)
        if not rows:
            return {"photo": pid, "faces": 0}
        if face is not None:
            if not 1 <= int(face) <= len(rows):
                raise ValueError(f"the picture has {len(rows)} faces, numbered 1 to {len(rows)}")
            chosen = rows[int(face) - 1]
        elif len(rows) == 1:
            chosen = rows[0]
        else:
            chosen = self.likely_face(rows, name)
            if chosen is None:
                return {"photo": pid, "faces": len(rows), "ask": True}
        try:
            target = self.person(name)
        except Unknown:
            target = None
        group = chosen["cluster"]
        named = group is not None and self.db.execute("SELECT name FROM clusters WHERE id = ?", (group,)).fetchone()["name"]
        if target is None:
            target = self.name(group, name)["id"] if group is not None and not named else self.new_cluster(tidy(name))
        elif group is not None and group != target and not named:
            self.move(group, target)
        self.db.execute("UPDATE faces SET cluster = ?, pinned = 1 WHERE id = ?", (target, chosen["id"]))
        self.db.commit()
        self.changed()
        self.drop_empty()
        self.add_aliases(target, aliases)
        return {"photo": pid, "faces": len(rows), "person": self.described(target)}

    def likely_face(self, rows, name):
        try:
            target = self.person(name)
        except Unknown:
            return None
        for row in rows:
            if row["cluster"] == target:
                return row
        cent = self.centroids().get(target)
        if cent is None:
            return None
        sims = self.vectors(rows) @ cent
        best = int(np.argmax(sims))
        ordered = sorted(sims, reverse=True)
        if sims[best] >= JOIN and (len(ordered) < 2 or ordered[0] - ordered[1] > 0.1):
            return rows[best]
        return None

    def faces_of_photo(self, pid):
        return self.db.execute("SELECT * FROM faces WHERE photo = ? ORDER BY x1", (pid,)).fetchall()

    def photo_of(self, ref):
        """A photo by its id, a chat file id or a picture's path."""
        ref = str(ref or "").strip()
        row = self.db.execute("SELECT * FROM photos WHERE id = ?", (ref,)).fetchone()
        if row is None:
            bare = ref.removeprefix("chat:")
            hit = self.db.execute("SELECT photo FROM refs WHERE ref IN (?, ?, ?)", (ref, bare, "chat:" + bare)).fetchone()
            row = hit and self.db.execute("SELECT * FROM photos WHERE id = ?", (hit["photo"],)).fetchone()
        if not row:
            raise LookupError(f"no photo {ref[:60]}")
        return row

    def best(self, cluster, count=4):
        """The person's best photos: big, sharp faces first, pictures of them alone before group ones,
        newer before older, each picture once and only pictures still on disk."""
        rows = self.db.execute(
            "SELECT faces.*, photos.path, photos.taken, photos.source, photos.ref, photos.width, photos.height, "
            "(SELECT COUNT(*) FROM faces other WHERE other.photo = faces.photo) AS together "
            "FROM faces JOIN photos ON photos.id = faces.photo WHERE cluster = ? AND forgotten = 0", (cluster,)).fetchall()
        newest = max([row["taken"] or 0 for row in rows] or [0])

        def rank(row):
            size = min(1.0, (row["px"] or 0) / 200.0)
            alone = 1.0 / max(1, row["together"])
            fresh = 1.0 if not newest else max(0.0, 1 - (newest - (row["taken"] or 0)) / (5 * 365 * 86400))
            return row["score"] * (0.5 + size) * (0.6 + 0.4 * alone) * (0.8 + 0.2 * fresh) + 0.2 * row["pinned"]

        out, used = [], set()
        for row in sorted(rows, key=rank, reverse=True):
            if row["photo"] in used or not row["path"] or not Path(row["path"]).is_file():
                continue
            used.add(row["photo"])
            out.append(row)
            if len(out) >= count:
                break
        return out

    def show(self, name, count=4, side=SHOW_SIDE):
        cluster = self.person(name)
        photos = []
        for row in self.best(cluster, count):
            try:
                image = ImageOps.exif_transpose(Image.open(row["path"]))
                photos.append({"id": row["photo"], "source": row["source"], "taken": row["taken"],
                               "jpeg": jpeg(image, side)})
            except OSError:
                continue
        return {"person": self.described(cluster), "photos": photos}

    def montage(self, face_rows, numbered=True):
        """The faces side by side in a grid, numbered from 1 when asked."""
        crops = []
        for row in face_rows:
            path = self.crop_path(row["id"])
            if path.is_file():
                crops.append(Image.open(path).convert("RGB").resize((TILE, TILE)))
        if not crops:
            return b""
        columns = min(4, len(crops))
        rows = (len(crops) + columns - 1) // columns
        gap = 6
        sheet = Image.new("RGB", (columns * TILE + (columns + 1) * gap, rows * TILE + (rows + 1) * gap), (24, 22, 28))
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.load_default(size=22)
        except TypeError:
            font = ImageFont.load_default()
        for i, crop in enumerate(crops):
            x, y = gap + (i % columns) * (TILE + gap), gap + (i // columns) * (TILE + gap)
            sheet.paste(crop, (x, y))
            if numbered:
                draw.rectangle((x, y, x + 30, y + 28), fill=(24, 22, 28))
                draw.text((x + 7, y + 2), str(i + 1), fill=(240, 236, 244), font=font)
        return jpeg(sheet, 4096, 90)

    def group_faces(self, cluster, count=12):
        rows = self.db.execute("SELECT faces.* FROM faces JOIN photos ON photos.id = faces.photo "
                               "WHERE cluster = ? AND forgotten = 0 ORDER BY score * px DESC", (cluster,)).fetchall()
        out, used = [], set()
        for row in rows:
            if row["photo"] not in used:
                used.add(row["photo"])
                out.append(row)
        return out[:count]

    def unnamed(self, count=3, least=2):
        rows = self.db.execute(
            "SELECT clusters.id, COUNT(*) AS faces, COUNT(DISTINCT faces.photo) AS photos FROM clusters "
            "JOIN faces ON faces.cluster = clusters.id JOIN photos ON photos.id = faces.photo "
            "WHERE clusters.name IS NULL AND photos.forgotten = 0 GROUP BY clusters.id HAVING photos >= ? "
            "ORDER BY photos DESC, clusters.id LIMIT ?", (least, count)).fetchall()
        return [{"id": row["id"], "faces": row["faces"], "photos": row["photos"],
                 "sheet": self.montage(self.group_faces(row["id"]), numbered=False)} for row in rows]

    def unnamed_ids(self, least=2, count=50):
        rows = self.db.execute(
            "SELECT clusters.id, COUNT(DISTINCT faces.photo) AS photos FROM clusters JOIN faces ON faces.cluster = clusters.id "
            "WHERE clusters.name IS NULL GROUP BY clusters.id HAVING photos >= ? ORDER BY photos DESC LIMIT ?", (least, count)).fetchall()
        return [row["id"] for row in rows]

    def people(self):
        rows = self.db.execute("SELECT id FROM clusters WHERE name IS NOT NULL ORDER BY name COLLATE NOCASE").fetchall()
        return [self.described(row["id"]) for row in rows]

    def forget_person(self, name):
        cluster = self.person(name)
        person = self.described(cluster)
        for row in self.db.execute("SELECT id FROM faces WHERE cluster = ?", (cluster,)).fetchall():
            self.crop_path(row["id"]).unlink(missing_ok=True)
        self.db.execute("DELETE FROM faces WHERE cluster = ?", (cluster,))
        self.db.execute("DELETE FROM aliases WHERE cluster = ?", (cluster,))
        self.db.execute("DELETE FROM clusters WHERE id = ?", (cluster,))
        self.db.commit()
        self.changed()
        return person

    def forget_photo(self, ref):
        row = self.photo_of(ref)
        for face in self.faces_of_photo(row["id"]):
            self.crop_path(face["id"]).unlink(missing_ok=True)
        self.db.execute("DELETE FROM faces WHERE photo = ?", (row["id"],))
        self.db.execute("UPDATE photos SET forgotten = 1, faces = 0 WHERE id = ?", (row["id"],))
        if row["source"] != "pictures" and row["path"]:
            Path(row["path"]).unlink(missing_ok=True)
            self.db.execute("UPDATE photos SET path = '' WHERE id = ?", (row["id"],))
        self.db.commit()
        self.changed()
        self.drop_empty()
        return row["id"]

    def status(self):
        one = lambda sql: self.db.execute(sql).fetchone()[0]
        return {
            "ready": self.models.ready(),
            "photos": one("SELECT COUNT(*) FROM photos WHERE forgotten = 0"),
            "faces": one("SELECT COUNT(*) FROM faces"),
            "people": one("SELECT COUNT(*) FROM clusters WHERE name IS NOT NULL"),
            "unnamed": one("SELECT COUNT(*) FROM (SELECT clusters.id FROM clusters JOIN faces ON faces.cluster = clusters.id "
                           "WHERE clusters.name IS NULL GROUP BY clusters.id HAVING COUNT(DISTINCT faces.photo) >= 2)"),
            "last_scan": float(self.meta("last_scan", "0") or 0),
        }
