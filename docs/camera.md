# The room camera

A webcam in the room, watched live from the apps. One process owns the device; everything that
wants a picture reads frames from it.

```
webcam ─ camera/server.py (diablo-camera.service, the box it hangs on, tailnet only)
            │  /frame.jpg  /stream.mjpg  /health
            ├─ hub/camera.py ─ GET /v1/camera, GET /v1/camera/frame ─ app/, phone/
            ├─ a browser on the tailnet (/)
            └─ later: object and pose detection, as one more reader
```

## The capture service

`camera/server.py` is standard library Python and runs ffmpeg. It opens the camera only while
someone reads frames: the first request starts ffmpeg, and ten seconds after the last frame was
asked for (`DIABLO_CAMERA_IDLE_S`) with no stream open, it stops it, so the camera is dark when
nobody watches. ffmpeg passes the camera's own MJPEG through untouched (`-c:v copy`), or turns the
picture when the camera hangs at an angle (`DIABLO_CAMERA_ROTATE`), which costs about half a core
at 1280x720 and 30 fps while someone watches and nothing otherwise.

It binds to the box's tailnet IPv4 address and answers only the tailnet (100.64.0.0/10) and the
box itself.

| Path | What |
|---|---|
| `/health` | `state` (idle, starting, live, no_camera, failed), `detail`, `rotate`, `size`, `fps`, `readers`, `seq`, `age_s` |
| `/frame.jpg?after=N&wait=S` | The first frame newer than N (the current one when left out), waiting up to S seconds. `X-Camera-Frame` carries its number. 503 with the health body when none comes. |
| `/stream.mjpg` | `multipart/x-mixed-replace`, for a browser or a detector that wants every frame. |
| `/` | A page that shows the stream. |

A detector is one more reader: it pulls `/stream.mjpg` or loops on `/frame.jpg?after=N`, and the
camera stays on while it runs. Nothing else ever opens the device.

### Settings

In `~/.config/diablo/local.env` on the box the camera hangs on (`deploy/local.env.example`):

| Key | Default | |
|---|---|---|
| `DIABLO_CAMERA_DEVICE` | `/dev/video0` | Use the stable `/dev/v4l/by-id/...-video-index0` path. |
| `DIABLO_CAMERA_ROTATE` | `0` | 0, 90, 180 or 270. |
| `DIABLO_CAMERA_SIZE` | `1280x720` | A mode the camera offers (`v4l2-ctl --list-formats-ext`). |
| `DIABLO_CAMERA_FPS` | `30` | |
| `DIABLO_CAMERA_QUALITY` | `5` | ffmpeg `-q:v` when turning, 2 best to 31 worst. |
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
again after a change to `camera/`. The user needs the `video` group; a user manager started
before the group was added does not have it until the next boot.

## Through the hub

The apps only talk to the hub, under their device token, so the standby and pairing work as for
everything else. `GET /v1/camera` relays `/health` with `host`, the camera box's short name, and
says `away` when that box does not answer. `GET /v1/camera/frame` waits for the next frame and
returns it as `image/jpeg`, or 503 with the same body as `/v1/camera`.

## In the apps

Camera, one tap from Home: the button beside the listening pill in `app/` (a row in the drawer and
the overview too) and the camera button on the den in `phone/`. Each frame loads behind the one on
show and takes its place once drawn, so the picture never blinks; asking for frames is what keeps
the camera on, and leaving the page or the app lets it go dark. A tap shows it full screen, the
cross or back closes that. When frames stop, the page asks the hub why and says it: waiting,
the camera's box away, unplugged, stopped, or the hub away.
