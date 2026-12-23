# The room guard

Somebody comes into the room while he is out: the desktop's screen locks at once, and then his phone hears of it.

```
camera/server.py ─ /vision ─ guard/service.py (diablo-room-guard.service, the camera's box)
                               ├─ ssh ─ the desktop: loginctl lock-session, then a check that it is locked
                               ├─ POST /v1/notify ─ the main hub, else the standby
                               └─ GET /v1/phone/home ─ whether his phone is at home
```

It reads what the detector already sees (docs/camera.md), so it opens no camera, runs no model and keeps no
picture. It has no command that unlocks a screen, and it needs no root.

## When it is armed

| His phone | The guard |
|---|---|
| away | armed |
| at home | not armed |
| unknown | stays as it was, and arms once the room has been empty for 10 minutes |

The hub judges the phone (`hub/athome.py`, `DIABLO_HOME_AT` on the main hub) on a location at most five minutes
old. Reminders also take a hand at the desk as him being home; the guard never does, since that hand
may be the reason it is there. The guard asks every minute, and has the phone send a new location every three.

An unlock while somebody is in the room took his password. Unless his phone is away it is him, and the
guard stands down until the room has been empty for 10 minutes again. With his phone away it stays armed, but this
entry has had its lock and its message, so the screen is not locked again before the next one.

A phone that says home for up to five minutes after he left keeps the guard down for that long.

## Who counts as in the room

`DIABLO_GUARD_IGNORE` names the windows, doorways, mirrors and screens in the picture. Someone whose box lies 70% or
more inside those zones is outside, or a picture. Someone standing in front of a window reaches past its
frame and counts.

## An entry

The lock goes first and waits for nothing else. The session at the seat is locked over ssh, and the screen counts as
locked once the compositor or logind says so, as in locked mode (hub/lockguard.py). That is tried three times,
then he is told how it went, and a screen still open is tried again every 5 seconds while somebody is there.

One entry is one message, until the room has been empty for a minute. A message no hub takes is sent again for six
hours under the same key, so it never arrives twice. A restart in the middle goes on with the lock and the message.

## When it cannot see

No detection for 45 seconds while armed is told once: the camera is off, unplugged or broken, or the room is
too dark. It is told again only after a minute of clear sight. Time without sight never counts as an empty room.

Dark is a light level under 12 of 255 (`light` in a detection). On recorded frames of the room, with one frame to
find a person in:

| Light | Found |
|---|---|
| 62, evening lamps | 494 of 500 |
| 31 | 52 of 55 |
| 15 | 41 of 55 |
| 7 | 3 of 55 |

The darker rows are the same frames dimmed with noise added. Dimmed frames made brighter again were found no
more often, so the detector does not do that.

## Using it

```bash
deploy/room-guard-install.sh
diablo-guard status
diablo-guard off
diablo-guard on
```

Off lasts through a restart. Diablo has the same three as his `room_guard` tool, refused while the desktop is locked.
On the tailnet it is `GET /status` and, with the machine token, `POST /power` with `{"on": false}` on port 8770.

| Key | Default | |
|---|---|---|
| `DIABLO_GUARD_IGNORE` | none | `name=x1,y1,x2,y2`, split by `;`, in fractions of the picture from its top left. |
| `DIABLO_GUARD_DESK` | the desktop in `DIABLO_FLEET` | The ssh name of the box to lock. |
| `DIABLO_GUARD_EMPTY_MIN` | `10` | |
| `DIABLO_GUARD_GONE_S` | `60` | How long the room is empty before the next person is a new entry. |
| `DIABLO_GUARD_PORT` | `8770` | |
| `DIABLO_GUARD_TOKEN` | `hub_token` of the box's own config | |
| `DIABLO_GUARD_URL` | port 8770 on the camera's box | On the hubs. |
