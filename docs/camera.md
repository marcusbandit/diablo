# The room camera

A webcam in the room, watched live from the apps, with a detector that finds people, their pose,
simple gestures and objects. One process owns the device; everything that wants a picture reads
frames from it.

```
webcam ─ camera/server.py (diablo-camera.service, the box it hangs on, tailnet only)
            │  /stream.mjpg  /frame.jpg  /vision  /health  /power
            ├─ vision/service.py (diablo-vision.service) reads /stream.mjpg, posts /vision
            ├─ hub/parts/camera/camera.py ─ GET /v1/camera, /v1/camera/stream, /v1/camera/vision ─ app/, phone/
            └─ a browser on the tailnet (/)
```

## The capture service

`camera/server.py` is standard library Python and runs ffmpeg. It opens the camera only while
someone reads frames: the first request starts ffmpeg, and ten seconds after the last frame was
asked for (`DIABLO_CAMERA_IDLE_S`) with no stream open, it stops it. The detector is a reader that
never leaves, so the camera stays on while `diablo-vision` runs.

ffmpeg takes the camera's MJPEG at the capture size, turns it when the camera hangs at an angle
(`DIABLO_CAMERA_ROTATE`), shrinks it to the view size (`DIABLO_CAMERA_VIEW`, the long side, 960 by
default) and lifts dark pictures (`DIABLO_CAMERA_GAMMA`). At 1280x720 in and 960x540 out that is
about a third of a core at 30 fps and 35 to 65 KB a frame. Only when nothing needs changing does it
pass the camera's own JPEGs through, which are about 300 KB each.

It binds to the box's tailnet IPv4 address and answers only peers on the tailnet (100.64.0.0/10).

### Off and on

`POST /power` with `{"on": false}` turns the camera off: ffmpeg is stopped at once, so the device is
let go and its light goes out, no frames are made, and the detector, which reads frames, runs
nothing. Every reader is refused with 503 and `{"state": "off"}` until `{"on": true}`. The choice is
kept in `~/.local/state/diablo/camera-power.json` (`DIABLO_CAMERA_POWER_FILE`), so a restart of the
service or the box keeps the camera off. The detector asks again every second while it is off, so
detection is back within a moment of it being turned on. The apps turn it off and on through the
hub (`POST /v1/camera/power`), and Diablo with his `room_camera` tool.

| Path | What |
|---|---|
| `/health` | `state` (idle, starting, live, no_camera, failed, off), `on`, `detail`, `rotate`, `size`, `view`, `fps`, `readers`, `seq`, `age_s`, `vision_age_s` |
| `/stream.mjpg?fps=F` | `multipart/x-mixed-replace`, each part a JPEG with `X-Camera-Frame` and, when the detector saw something new since the last part, `X-Vision` (below). `fps` caps the rate for that reader. A reader that falls behind gets the newest frame, never a queue. |
| `/frame.jpg?after=N&wait=S` | One frame newer than N, waiting up to S seconds; 503 with the health body when none comes. |
| `/vision?after=N&wait=S` | The newest detection newer than N, or `{"state": "none"}`. POST is for the detector, from this box only. |
| `/power` | POST `{"on": false}` or `{"on": true}` from the tailnet; answers the `/health` body. |
| `/` | A page that shows the stream. |

### Frame rate and light

A typical webcam's auto exposure lengthens each frame in a dim room until it delivers 7.5 fps, whatever
fps was asked for. Turning exposure to manual keeps 30 fps but leaves an evening room nearly black,
since the camera has no gain control. What works is lowering `brightness`, which is also the auto
exposure's target: at 30 it keeps 24 to 30 fps in the same light, and a gamma of 1.3 in ffmpeg
brings the picture back up for nearly nothing. The camera forgets its controls when it is plugged
in again, so `DIABLO_CAMERA_CONTROLS` is applied on every start. In Europe set
`power_line_frequency=1` (50 Hz) against flicker.

### Settings

In `~/.config/diablo/local.env` on the box the camera hangs on (`deploy/local.env.example`):

| Key | Default | |
|---|---|---|
| `DIABLO_CAMERA_DEVICE` | `/dev/video0` | Use the stable `/dev/v4l/by-id/...-video-index0` path. |
| `DIABLO_CAMERA_ROTATE` | `0` | 0, 90, 180 or 270. |
| `DIABLO_CAMERA_SIZE` | `1280x720` | A mode the camera offers (`v4l2-ctl --list-formats-ext`). |
| `DIABLO_CAMERA_FPS` | `30` | |
| `DIABLO_CAMERA_VIEW` | `960` | Long side of the picture readers get; 0 keeps the capture size. |
| `DIABLO_CAMERA_GAMMA` | `1.0` | Above 1 lifts the dark parts. |
| `DIABLO_CAMERA_CONTROLS` | none | Comma separated `name=value` for `v4l2-ctl -c`. |
| `DIABLO_CAMERA_QUALITY` | `5` | ffmpeg `-q:v`, 2 best to 31 worst. |
| `DIABLO_CAMERA_IDLE_S` | `10` | |
| `DIABLO_CAMERA_BIND` | `tailscale ip -4` | |
| `DIABLO_CAMERA_PORT` | `8759` | |

On the hubs, `DIABLO_CAMERA_URL` says where the service answers. Left out, it is port 8759 on the
standby hub's box, the host of `DIABLO_STANDBY_URL`.

### Installing

```bash
deploy/camera-install.sh
```

It copies `camera/` to `~/.local/share/diablo-camera`, installs and starts the user unit. Run it
again after a change to `camera/`. The user needs the `video` group. Someone logged in at the box opens the camera
through the seat instead, and that ends at logout; from then on the service runs ffmpeg and v4l2-ctl through
`sg` or `newgrp`, since a user manager started before the group was added does not have it until the next boot.

## The detector

`vision/service.py` (`diablo-vision.service`) reads `/stream.mjpg` at its own rate
(`DIABLO_VISION_FPS`, 8), always the newest frame, and runs YOLO26n pose on each one with
`DIABLO_VISION_THREADS` (2) threads. YOLO26m objects run on a thread of their own every
`DIABLO_VISION_OBJECTS_S` (2 s) with `DIABLO_VISION_OBJECT_THREADS` (1), so the larger model never
holds up a pose pass. Both are ONNX on the CPU; `DIABLO_VISION_POSE` and
`DIABLO_VISION_OBJECT_MODEL` name other models in the models directory. `vision/detector.py` is the
numpy around them: decoding (YOLO11's raw head and YOLO26's one row per finding), a tracker that
keeps each person's id by box overlap, and the gesture rules. What it saw goes back to the camera
service as a POST to `/vision`, so the viewers' stream carries it and the hub can serve it. The
viewer stream never waits for the detector.

The tracker steadies what it hands on. A box whose keypoints average under 0.4 confidence is no
person: the model is sure something is there but finds no body in it, which is what a heap of
clothes looks like. Someone new shows once seen in two frames, or at once when the model scores
them 0.7 or more. Someone the model misses for a frame is held where last seen for half a second.
Keypoints pass through a One Euro filter, so a still hand stops shivering and a moving one keeps
up; the gesture rules read the model's own keypoints, since a smoothed wave is a smaller wave.

On a laptop class CPU (6 cores) a pose pass takes about 36 ms and an objects pass about 550 ms on
its one thread, so 8 fps and objects every 2 s use about 0.8 of a core, and a detection is posted
about 46 ms after its frame arrives. The unit is capped at 900 MB and 150% CPU at nice 10, and
holds about 450 MB.

A detection, as `X-Vision` on the stream and from `/v1/camera/vision`:

```json
{
  "seq": 812, "t": 1765300000.123, "size": [960, 540], "light": 61.8, "fps": 7.9,
  "people": [{"id": 3, "box": [0.41, 0.12, 0.63, 0.95], "score": 0.91,
              "keypoints": [[0.52, 0.18, 0.98], "...17 COCO keypoints, x, y, confidence"],
              "gestures": ["hand_up_right"]}],
  "objects": [{"label": "chair", "box": [0.2, 0.5, 0.35, 0.9], "score": 0.82}],
  "objects_age_s": 0.4,
  "gestures": [{"person": 3, "name": "hand_up_right"}],
  "ms": {"decode": 6.4, "pose": 35.2, "objects": 31.0, "latency": 58.1}
}
```

Coordinates are fractions of the picture. `light` is how light the frame was, from 0 to 255. Keypoints follow COCO (nose, eyes, ears, shoulders,
elbows, wrists, hips, knees, ankles), left and right being the person's own. `ms.latency` is from
the frame arriving to the result being posted.

Gestures, per person:

| Name | When |
|---|---|
| `hand_up_left`, `hand_up_right` | That wrist is above the shoulder by half a shoulder width, held for a quarter second. |
| `both_hands_up` | Both of the above. |
| `wave_left`, `wave_right` | A raised hand swings across its elbow and back at least twice within 1.6 s. |

### Installing

```bash
deploy/vision-install.sh
```

It copies `vision/` and `camera/` to `~/.local/share/diablo-vision`, makes a venv there from
`vision/requirements.txt` with uv, and installs and starts the unit. The two models are made on
the box the first time, in a throwaway venv with ultralytics and a CPU-only torch that is removed
afterwards; they live in `~/.local/share/diablo-vision/models` and never go in the repo
(YOLO11 is AGPL-3.0).

## Through the hub

The apps only talk to the hub, under their device token, so the standby and pairing work as for
everything else.

| Route | What |
|---|---|
| `GET /v1/camera` | `/health` with `host`, the camera box's short name; `away` when that box does not answer. |
| `GET /v1/camera/stream?fps=F` | The live stream, the same multipart parts as `/stream.mjpg`. One reader per viewer keeps only the newest frame, so a slow link gets fewer frames, never older ones, and a detection rides on the next frame that viewer gets. 503 with the status when no frame comes within 8 s. |
| `GET /v1/camera/vision?after=N&wait=S` | The newest detection, waiting up to 15 s for one newer than N. For features that act on gestures. |
| `GET /v1/camera/frame` | One frame at a time, for apps from before the stream. |
| `POST /v1/camera/power` | `{"on": false}` turns the camera off on its box, `{"on": true}` back on; answers the status, `away` when the box does not answer. |

## In the apps

Camera, one tap from Home: the button beside the listening pill in `app/`, and
in the overview's header when split, and the camera button on the den in `phone/`. The page reads the hub's stream
with a fetch whose body streams (expo/fetch on a phone). Each frame is drawn behind the one on show
and takes its place once drawn; a frame that arrives while one is still being drawn replaces the
one waiting, so the picture is never behind. Leaving the page or the app closes its stream; the
camera itself stays on while the detector runs, and goes dark only when nothing reads it. The figure button turns the pose overlay on and off:
each person's skeleton, a chip for a gesture, and objects as dashed boxes. When frames stop for
five seconds, the page asks the hub why and says it: waiting, the camera's box away, unplugged,
stopped, or the hub away.

The power button on the picture's top left corner turns the camera off. The page then shows no
picture, says the camera is off, and has one large button in the middle that turns it back on. The
state lives on the camera's box, so the page shows it the same after a reload, and while it is off
the page asks every three seconds whether Diablo turned it on.

## Measured

On 2026-12-09, in the evening with the room lamps on:

| | Before | After |
|---|---|---|
| The camera's own rate | 7.5 fps (auto exposure in dim light) | 24 to 30 fps (`brightness=30`, gamma 1.3) |
| Frame size | 113 KB at 1280x720 | about 37 KB at 960x540 |
| Through the hub | one request per frame, 71 ms each on the LAN | one stream, 30 fps, first frame in about 0.2 s |
| On the phone | about 2.5 fps | the stream's rate, less what the phone can draw |

## Measuring the detector

`vision/bench.py` scores the detector on frames saved from the room against what large models
found in them (`vision/label.py`, YOLO26x pose and objects at 1280 pixels, run on a box with a GPU).
A reference finding the large model scored 0.5 or more must be found; one it scored between 0.2 and
0.5 neither counts for nor against. Every third five minute block of frames is held out, so every
hour and light is on both sides. `--clip` runs the tracker over consecutive frames and counts what
flickers. The frames and labels stay on the camera's box, outside the repo.

```bash
python -m vision.bench FRAMES reference.json --held-out --pose models/yolo26n-pose.onnx --objects models/yolo26m.onnx
python -m vision.bench CLIP - --clip --pose models/yolo26n-pose.onnx
```

On 2026-12-09, 220 held out frames of the room in the evening, and a 75 s clip at 8 fps of someone
sitting at the desk:

| | Before (YOLO11n, autofocus) | After |
|---|---|---|
| Blurred frames | 22% (the autofocus hunts when someone moves) | 0% (`focus_absolute=9`, autofocus off) |
| People found | 97.1% | 96.1% |
| Found people who are people | 82.5% (a heap of pillows on the bed) | 100% |
| Keypoint similarity (OKS) | 0.879 | 0.887 |
| Raised hands seen | 5 of 6, none false | 5 of 6, none false |
| Objects found | 28.2% | 73.9% |
| Found objects that are right | 58.2% | 90.9% |
| Clip frames with the wrong number of people | 192 of 594 | 0 |
| New ids for the same person in the clip | 2 | 0 |
| Keypoint jitter in the clip | 4.8 px a frame | 1.6 px |
| Latency, frame in to result out | 58 ms | 46 ms |

The reference is itself a YOLO26 model, so it is kinder to the YOLO26 candidates on objects. A
YOLO26n pose model fine tuned on 300 room frames labeled this way found every person and no ghost,
with a keypoint similarity of 0.921, but it saw none of the six raised hands: frames of a person at
a desk teach it that arms stay down. Stock models with the tracker did as well on people and kept
the hands, so the service runs those.

