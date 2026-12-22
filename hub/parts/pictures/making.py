"""Making a picture or a video: what is asked, whether today's money has room for it, the call, and the artifact it becomes.

A picture is made while the turn waits. A video is started after his yes and fetched by the loop, which reads the open
jobs from the database, so a restart in the middle only makes it later.
"""

import asyncio
import json
import logging
import subprocess
import time

import httpx

from ... import deliver, duty, events, files, gate, images, lockguard, loops, parts, personas, questions, settings, usage
from . import catalog, providers, safety, store
from .catalog import PICTURE, VIDEO, money

log = logging.getLogger("diablo.pictures")

PROMPT_MOST = 2500
GIVEN_MOST = 4
EDGE, KEEP_BYTES = 2048, 1_500_000
BORN = time.time()
LOOK_EVERY_S = 10
# A video is given up when it is this old and this run of the hub has looked for it this long, so a night without a network
# or with the hub off does not lose one that was paid for.
GIVE_UP_S, LOOKED_S = 3 * 3600, 3600
first_looked = {}
WHATS = {PICTURE: "picture", VIDEO: "video"}


class Problem(Exception):
    """Why nothing was made, in words for the brain."""


def artifacts():
    return parts.other("artifacts", "artifacts")


def media():
    return parts.other("artifacts", "media")


def cap():
    try:
        value = float(settings.get("pictures.day_cap"))
    except (TypeError, ValueError):
        return 0.0
    return value if 0 <= value < 1e6 else 0.0


def changed():
    events.publish({"kind": "pictures"})


def ready():
    """Whether he turned it on and a provider has a key."""
    return settings.is_on(settings.get("pictures.use")) and catalog.picked(PICTURE) is not None


def model_for(kind):
    if duty.is_standby():
        raise Problem("the main hub is down, and only that one makes pictures and videos")
    model = catalog.picked(kind)
    if model is None:
        raise Problem(f"no provider with a key makes {WHATS[kind]}s; he can add one on the Pictures page")
    return model


def fit(data):
    """A photo small enough to send, its long edge at most EDGE."""
    size = images.image_size(data)
    if len(data) <= KEEP_BYTES and size and max(size) <= EDGE:
        return data
    try:
        import imageio_ffmpeg

        scale = f"scale='min({EDGE},iw)':'min({EDGE},ih)':force_original_aspect_ratio=decrease"
        done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", "pipe:0", "-frames:v", "1", "-vf", scale, "-q:v", "3",
                               "-f", "image2", "-c:v", "mjpeg", "pipe:1"], input=data, capture_output=True, timeout=30)
        if done.returncode == 0 and done.stdout[:2] == b"\xff\xd8":
            return done.stdout
    except (ImportError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        log.warning("could not make a photo smaller: %s", type(error).__name__)
    if len(data) > files.IMAGE_BYTES:
        raise Problem("that photo is too big to work from")
    return data


def sent(name):
    """A photo he sent, or None. The file behind an artifact is no such photo, also when he saved it and sent it back: nobody
    would know what it was made from. Raises Problem."""
    record = files.get(name)
    if record is not None:
        with open(record["path"], "rb") as handle:
            if media().known(handle.read()):
                raise Problem("that is the picture of an artifact; find it with artifact_find and name the artifact itself")
    return record


def opened(name, version=None):
    """What an id names, as {data, type, photo, person, artifact}: a picture among his artifacts, at that version or the
    newest, or a photo he sent. `person` says that a real person was seen in the photo it was made from. Raises Problem."""
    name = str(name or "").strip()
    record = sent(name)
    if record is not None:
        with open(record["path"], "rb") as handle:
            data = handle.read()
        if images.media_type(data) is None:
            raise Problem("that file is no picture")
        data = fit(data)
        return {"data": data, "type": images.media_type(data), "photo": True, "person": False, "artifact": None}
    found = drawn(name, version)
    about = media().spec(found["content"])
    data = fit(media().data(about.get("media")) or b"")
    if images.media_type(data) is None:
        raise Problem(f"the file of \"{found['title']}\" is missing")
    return {"data": data, "type": images.media_type(data), "photo": bool(about.get("photo")), "person": bool(about.get("person")), "artifact": found}


def drawn(name, version=None):
    found = artifact(name, version)
    if found["kind"] != PICTURE:
        raise Problem(f"\"{found['title']}\" is no picture")
    return found


def artifact(name, version=None):
    try:
        found = artifacts().get(name, version)
    except artifacts().ArtifactProblem as problem:
        raise Problem(str(problem)) from None
    if found["deleted"]:
        raise Problem(f"\"{found['title']}\" is deleted; bring it back first")
    return found


def asked_for(kind, arguments):
    """The request as it is checked, before anything is opened or paid. Raises Problem."""
    what = WHATS[kind]
    prompt = str(arguments.get("prompt") or "").strip()
    if not prompt:
        raise Problem(f"say in prompt what the {what} shows")
    if len(prompt) > PROMPT_MOST:
        raise Problem(f"the prompt is over {PROMPT_MOST} characters")
    title = " ".join(str(arguments.get("title") or "").split())[:120]
    changes = str(arguments.get("artifact") or "").strip()
    if not title and not changes:
        raise Problem("a new one needs a title")
    refused = safety.words(f"{prompt} {title}")
    if refused:
        raise Problem(refused)
    shape = str(arguments.get("shape") or "").strip().lower()
    if shape and shape not in catalog.SHAPES[kind]:
        raise Problem(f"shape is one of {', '.join(catalog.SHAPES[kind])}")
    return {"prompt": prompt, "title": title, "artifact": changes, "shape": shape}


def shape_of(about):
    """The shape nearest to that of the picture that is changed."""
    width, height = about.get("width") or 1, about.get("height") or 1
    return "wide" if width > height * 1.2 else "tall" if height > width * 1.2 else "square"


def reserve(model, asked, expected, conv, turn, persona, origin=""):
    try:
        return store.begin(model.kind, model.id, asked["title"], {**asked, "conv": conv, "turn": turn or "", "persona": persona, "origin": origin}, expected, cap())
    except store.OverCap as over:
        raise Problem(f"not made: it costs {money(expected)}, and {money(over.spent)} of today's {money(cap())} is used. "
                      "Only he can raise the daily limit, on the Pictures page") from None


def paid(model, cost, ok=True):
    """The call in Usage."""
    usage.record(model.provider, model.model, "calls", 1, cost=cost, origin="pictures", ok=ok)


def kept(model, asked, data, photo, person=False, seconds=0):
    """The bytes as an artifact: the next version of the one he changed, or a new one. When that one got a newer version
    meanwhile or is gone, it becomes one of its own, since it is paid for."""
    about = media().keep(model.kind, data)
    content = json.dumps({**about, **({"seconds": seconds} if seconds else {}), **({"photo": True} if photo else {}), **({"person": True} if person else {}), "model": model.name,
                          "prompt": asked["prompt"]}, ensure_ascii=False)
    more = {"conv": asked.get("conv") or "main", "turn": asked.get("turn") or None, "by": asked.get("persona") or "", "touch": model.kind == PICTURE}
    if asked["artifact"]:
        try:
            return artifacts().update(asked["artifact"], asked["base"], content=content, title=asked["title"] or None, note=asked["prompt"], **more)
        except artifacts().ArtifactProblem as problem:
            log.info("a changed %s becomes one of its own: %s", WHATS[model.kind], problem)
    return artifacts().create(model.kind, asked["title"] or asked["was"], content, **more)


def make_picture(arguments, conv="main", turn=None, persona=None):
    """Makes a picture, or a new version of one, and says what it cost. Raises Problem."""
    asked, model = asked_for(PICTURE, arguments), model_for(PICTURE)
    given = []
    if asked["artifact"]:
        now = opened(asked["artifact"])
        if now["artifact"] is None:
            raise Problem("artifact is the id of a picture among his artifacts; a photo goes in from")
        asked.update(artifact=now["artifact"]["id"], base=now["artifact"]["version"], was=now["artifact"]["title"])
        asked["shape"] = asked["shape"] or shape_of(media().spec(now["artifact"]["content"]))
        given.append(now)
    listed = arguments.get("from") or []
    if not isinstance(listed, list) or len(listed) + len(given) > GIVEN_MOST:
        raise Problem(f"from is a list of at most {GIVEN_MOST} pictures")
    given += [opened(name) for name in listed]
    asked["shape"] = asked["shape"] or "square"
    photos = [each for each in given if each["photo"]]
    for photo in photos:
        refused, photo["person"] = safety.judged((photo["data"], photo["type"]), asked["prompt"], person=photo["person"])
        if refused:
            raise Problem(refused)
    expected = model.cost(given=len(given))
    job = reserve(model, asked, expected, conv, turn or questions.turns.get(conv), personas.of(persona))
    prompt = (safety.KEEP if photos else "") + asked["prompt"]
    try:
        data, cost = providers.of(model).picture(model, prompt, asked["shape"], [(each["data"], each["type"]) for each in given])
    except providers.Refused as refused:
        store.end(job, store.FAILED, problem=refused)
        paid(model, 0.0, ok=False)
        raise Problem(f"{catalog.PROVIDERS[model.provider]} did not make it and it cost nothing: {refused}") from None
    except providers.Unsure as unsure:
        store.end(job, store.LOST, problem=unsure)
        paid(model, None, ok=False)
        raise Problem(f"no picture came back from {catalog.PROVIDERS[model.provider]}: {unsure}. It may have cost {money(expected)}. Do not try again before he says so") from None
    except Exception:
        store.end(job, store.LOST, problem="it broke off")
        paid(model, None, ok=False)
        raise
    cost = expected if cost is None else cost
    store.note(job, cost=cost)
    paid(model, cost)
    try:
        for photo in photos:
            refused, photo["person"] = safety.judged((photo["data"], photo["type"]), asked["prompt"], after=(data, images.media_type(data) or "image/png"),
                                                     person=photo["person"])
            if refused:
                store.end(job, store.LOST, cost, "it was not fit to show")
                raise Problem(f"made and thrown away, and it cost {money(cost)}. " + (
                    "It could not be checked against the photo." if refused == safety.NO_LOOK else refused))
        found = kept(model, asked | {"conv": conv, "turn": turn or questions.turns.get(conv), "persona": personas.of(persona)}, data, bool(photos),
                     any(photo["person"] for photo in photos))
    except media().MediaProblem as problem:
        store.end(job, store.LOST, cost, problem)
        raise Problem(f"what came back could not be kept: {problem}") from None
    finally:
        changed()
    store.end(job, store.DONE, cost, artifact=found["id"], version=found["version"])
    parts.other("artifacts", "tool").announce(found)
    changed()
    return (f"made artifact {found['id']}, \"{found['title']}\", version {found['version']}, for {money(cost)}; {money(store.spent())} of today's {money(cap())} is used. "
            "The picture goes with your reply by itself.")


def video_wanted(arguments):
    """(the request, the model, its price) of a video, checked as far as it can be without opening anything. The card and
    the run both start here, so what he said yes to is what is made. Raises Problem."""
    asked, model = asked_for(VIDEO, arguments), model_for(VIDEO)
    seconds = arguments.get("seconds", catalog.USUAL_SECONDS)
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 1 <= seconds <= 60:
        raise Problem("seconds is a whole number")
    # A model that makes only some lengths makes the nearest one, and the card says which.
    asked["seconds"] = min(model.seconds, key=lambda each: (abs(each - seconds), each))
    asked["shape"] = asked["shape"] or "wide"
    asked["first"], asked["first_version"] = str(arguments.get("picture") or "").strip(), 0
    photo = sent(asked["first"]) if asked["first"] else None
    if photo is not None:
        asked["starts"] = f"your photo {photo['name']}"[:120]
    elif asked["first"]:
        found = drawn(asked["first"])
        if media().spec(found["content"]).get("person"):
            raise Problem(safety.MOVES)
        # The card names the version and the run opens that one, so a picture changed after his yes asks again.
        asked.update(first=found["id"], first_version=found["version"], starts=f"{found['title'][:80]}, version {found['version']}")
    if asked["artifact"]:
        found = artifact(asked["artifact"])
        if found["kind"] != VIDEO:
            raise Problem(f"\"{found['title']}\" is no video")
        asked.update(artifact=found["id"], base=found["version"], was=found["title"])
    expected = model.cost(asked["seconds"], 1 if asked["first"] else 0)
    used = store.spent()
    if used + expected > cap():
        raise Problem(f"it costs {money(expected)}, and {money(used)} of today's {money(cap())} is used. Only he can raise the daily limit, on the Pictures page")
    return asked, model, expected


def start_video(arguments, conv="main", turn=None, persona=None, guard="main"):
    """Starts a video he said yes to. Raises gate.NotDone while nothing was started, which leaves his yes standing."""
    try:
        asked, model, expected = video_wanted(arguments)
        first = opened(asked["first"], asked["first_version"] or None) if asked["first"] else None
        if first and first["photo"]:
            refused, _ = safety.judged((first["data"], first["type"]), asked["prompt"], video=True, person=first["person"])
            if refused:
                raise Problem(refused)
        asked["photo"] = bool(first and first["photo"])
        job = reserve(model, asked, expected, conv, turn, personas.of(persona), str(lockguard.armed(guard).get("origin") or ""))
    except Problem as problem:
        raise gate.NotDone(str(problem)) from None
    try:
        where = providers.of(model).start(model, asked["prompt"], asked["shape"], asked["seconds"], (first["data"], first["type"]) if first else None)
    except providers.Refused as refused:
        store.end(job, store.FAILED, problem=refused)
        paid(model, 0.0, ok=False)
        changed()
        raise gate.NotDone(f"{catalog.PROVIDERS[model.provider]} did not start it and it cost nothing: {refused}") from None
    except Exception as unsure:
        store.end(job, store.LOST, problem=unsure if isinstance(unsure, providers.Unsure) else "it broke off")
        paid(model, None, ok=False)
        changed()
        if not isinstance(unsure, providers.Unsure):
            raise
        return f"nobody knows whether it started: {unsure}. It may cost {money(expected)}. Tell him, and do not try again before he says so."
    store.note(job, remote=where)
    changed()
    return (f"started, {asked['seconds']} seconds for {money(expected)}. It takes some minutes and comes to him by itself when it is there. "
            "Say so in one line and do not wait for it.")


def fetch(job, now=None):
    """Looks at one video that is being made. What to tell him, as (text, the block or None), or None while it runs."""
    now = time.time() if now is None else now
    asked, model = job["asked"], catalog.BY_ID.get(job["model"])
    title = asked["title"] or asked.get("was") or ""
    given_up = now - job["created"] >= GIVE_UP_S and now - first_looked.setdefault(job["id"], now) >= LOOKED_S
    if model is None or not job["remote"]:
        if model is not None:
            paid(model, None, ok=False)
        store.end(job["id"], store.LOST, problem="the hub restarted while it was being started")
        return f"I don't know whether the video \"{title}\" was started: I restarted right then. It may have cost {money(job['expected'])}.", None
    try:
        state, data, cost, problem = providers.of(model).check(job["remote"])
    except (httpx.HTTPError, providers.Unsure) as error:
        if not given_up:
            log.info("the video %s could not be looked up: %s", job["id"], type(error).__name__)
            return None
        state, data, cost, problem = "failed", b"", None, "the provider stopped answering"
    if state == "running" and given_up:
        state, problem = "failed", "it took over three hours"
    if state == "running":
        return None
    if state == "done":
        try:
            found = kept(model, asked, data, asked.get("photo"), seconds=asked["seconds"])
        except media().MediaProblem as error:
            problem = str(error)
        else:
            cost = job["expected"] if cost is None else cost
            store.end(job["id"], store.DONE, cost, artifact=found["id"], version=found["version"])
            paid(model, cost)
            parts.other("artifacts", "tool").announce(found)
            whole = artifacts().get(found["id"])
            return f"The video \"{found['title']}\" is ready. It cost {money(cost)}.", artifacts().block(found, whole["content"])
    # A provider can charge for a video it then held back, and says so only when it knows.
    store.end(job["id"], store.LOST if cost is None else store.FAILED, cost, problem)
    paid(model, cost, ok=False)
    paid_for = f"It may have cost {money(job['expected'])}." if cost is None else f"It cost {money(cost)}." if cost else "It cost nothing."
    return f"The video \"{title}\" was not made: {problem}. {paid_for}", None


def interrupted():
    """Pictures the hub was making when it stopped: nobody will bring them any more."""
    for job in store.running(PICTURE):
        if job["created"] < BORN:
            store.end(job["id"], store.LOST, job["cost"], problem="the hub restarted while it was being made")
            model = catalog.BY_ID.get(job["model"])
            if model is not None and job["cost"] is None:
                paid(model, None, ok=False)


def unfinished():
    """Whether a video he paid for is still on its way, which the loop brings home with the part off too."""
    return bool(store.running(VIDEO))


async def look_once():
    for job in await asyncio.to_thread(store.running, VIDEO):
        if not job["remote"] and job["created"] >= BORN:
            continue
        said = await asyncio.to_thread(fetch, job)
        if said is None:
            continue
        first_looked.pop(job["id"], None)
        text, block = said
        await deliver.deliver(text, "report", objects=[block] if block else None, origin=job["asked"].get("origin") or "", client_id=f"pictures-{job['id']}")
        changed()


async def keep():
    """The loop of the part: brings the videos home."""
    await asyncio.to_thread(interrupted)
    while True:
        try:
            await look_once()
        except Exception:
            log.exception("could not look after the videos")
        if not await loops.rest(LOOK_EVERY_S):
            return
