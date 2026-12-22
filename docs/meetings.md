# A seat in an online meeting

Diablo can sit in a Google Meet, Zoom or Teams meeting as a guest: he hears everybody, can speak, and reads and writes the
chat. The seat is a service on the machine of his browser (docs/browser.md), in `hub/parts/meetings/box`. What the hub and
the service say to each other stands at the top of `box/service.py`.

## What it is

A Chrome of its own for each meeting, in the same sandbox and behind the same proxy as his browser. It is never the
browser he is signed in with: the profile starts empty in a folder made for the meeting, and the folder is deleted when he
leaves. systemd holds port 8764 and starts the service on the first request (`diablo-meeting.socket`); it ends a minute
after the last meeting. One meeting at a time. When the hub's line is gone for 20 seconds he leaves by himself.

`box/parcel.py` names the files to send: those in the folder and three of the browser's (`outfit.sh`, `inside.py`,
`outside.py`). `install.sh` is the browser's in its shape, with a folder, a key and an environment of its own.

## Where the page may go

A link is opened only when one of the services in `box/rooms.py` takes it, by its exact host and path. Of what follows the
path only the passcode is kept, never a token that stands for a person. The page itself can not leave the hosts of its
service: every address it wants to go to is looked at first. When it wants to go to a sign-in, he stops and says so.

He never gets around a waiting room, a sign-in or a captcha. He waits in a waiting room for up to 30 minutes and ends at
the other two. The browser does not hide that it is driven by a program, and he joins under the name the hub gives.

## The signs of a page

A page is read as assistive software sees it, and a button is known by its role and its name, in English and Danish. All
of them stand in one table, `SIGNS` in `box/rooms.py`. When a service renames a button, the fix is one line there.

## The sound

`box/sound.js` runs in every frame before the page does. It takes the first of these that is there: the tracks of other
people (WebRTC), what an audio element plays from a stream, and what the page plays through Web Audio. They are mixed to
8000 Hz. In place of the machine's devices the page gets one microphone, which plays what the hub sends, and no camera.
Nothing of it needs a script the page's content policy could stop, and his own voice is never in what is heard.

## The pictures

Nobody looks at the pictures, and decoding them is most of the work. `box/pictures.js` lets only whole pictures (key
frames) through to the decoder, about one in three seconds for each person. Where the policy of a page does not let that
script in, or the page has a transform of its own on a track, the pictures are decoded as always. The window is small (960
by 540), so services that send by the size of a tile send small pictures.

## Its way out

The sandbox has no network, so nothing goes by UDP. Sound and pictures go over TCP through the proxy. That works in Chrome
only with `--allow-loopback-in-peer-connection`: the loopback of the sandbox is the only network there, and without the
flag WebRTC looks for no way out at all. The flag opens nothing, since that loopback leads to the proxy alone.

What the services say about it:

| Service | Over TCP | Its own words |
|---|---|---|
| Google Meet | TLS on port 443 to `workspace.turns.goog` and `meet.turns.goog`; "If UDP ports are blocked, TCP will be used" | [Prepare your network for Meet](https://knowledge.workspace.google.com/admin/meet/prepare-your-network-for-meet-meetings-and-live-streams). It advises against a proxy, and says Meet uses the proxy settings of Chrome |
| Zoom | TCP 443 for all its clients, also through an HTTPS proxy | [Network firewall or proxy server settings](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0060548) |
| Teams | TCP 443 when UDP 3478 to 3481 is closed | [Call flows](https://learn.microsoft.com/en-us/microsoftteams/microsoft-teams-online-call-flows), [Call quality guide](https://learn.microsoft.com/en-us/microsoftteams/quality-of-experience-review-guide), [Proxy servers for Teams](https://learn.microsoft.com/en-us/microsoftteams/proxy-servers-for-skype-for-business-online), which advises against a proxy |

A lost packet is sent again over TCP and holds up what comes after it, so on a bad line the sound comes late instead of
with gaps.

What they say about guests and programs:

- Meet: somebody without a Google account writes a name, asks to join and is let in by a person ([Join a
  meeting](https://support.google.com/meet/answer/9303069?hl=en&co=GENIE.Platform%3DDesktop)). With asking to join
  switched off, he is refused at once ([Tips to control
  access](https://support.google.com/a/users/answer/11989526?hl=en)).
- Zoom (its help pages were read through a search engine only): the host decides whether the page offers the browser at
  all, and since July 2026 a guest passes an invisible captcha and has to sign in when it flags him ([Join from your
  browser](https://support.zoom.com/hc/en/article?id=zm_kb&sysparm_article=KB0067293)).
- Teams: an organisation can ask guests for an account, a code from a mail ([Join without an
  account](https://support.microsoft.com/en-us/office/join-a-meeting-without-an-account-in-microsoft-teams-c6efc38f-4e03-4e79-b28f-e65a4c039508))
  or a captcha ([Verification checks](https://learn.microsoft.com/en-us/microsoftteams/join-verification-check)), and it
  can hold or block programs it detects ([External
  bots](https://learn.microsoft.com/en-us/microsoftteams/manage-external-bots)). By default those wait in the lobby until
  the organiser lets them in.

## What it costs

Measured with the test's own meeting page (`tests/fakemeeting.py`), real WebRTC over TCP through the proxy, video of 640
by 360 from everybody, a minute after joining. Memory is what the unit itself holds, without the file cache, and CPU is
part of one core.

| Others | Memory, pictures as they come | CPU | Memory, key frames only | CPU |
|---|---|---|---|---|
| 1 | 294 MB | 41% | 325 MB | 33% |
| 4 | 316 MB | 65% | 331 MB | 44% |
| 9 | 350 MB | 112% | 457 MB | 58% |

With 9 people for two minutes the memory did not grow, and the unit never held more than 510 MB in those runs. The unit
gets 1 GB and no swap (`MemoryMax`), twice that. The real pages are surely bigger than this one. When a tab does not fit,
it is killed, the hub hears `crashed`, and the number in `diablo-meeting.service` is the first thing to look at. Holding
back the pictures halves the work with 9 people and costs up to 100 MB. It also makes the browser ask each person for a
whole picture about 19 times a minute. The network carries the same with and without it.

Sound takes about 0.14 seconds from the hub to the ear of another person, and 0.13 seconds back, with both ends on one
machine.

## Not known without the real pages

No page of Meet, Zoom or Teams that starts or joins a meeting was ever opened to build this. So these are open: whether
each service lets this browser in, whether its sound comes through over TCP in the browser (Zoom says so of its programs,
not of its web page), whether every name in `SIGNS` is right, whether the structure of their chat and their list of people
reads as expected, whether their page shows who speaks, and what their own scripts add to memory and CPU.
