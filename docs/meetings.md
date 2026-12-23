# Online meetings

`hub/parts/meetings` has Diablo sit in a Google Meet, Zoom or Teams meeting for him, as a guest. He writes down what is said, answers
when his name is said, and brings a document with the notes, the decisions and who does what. The conversation is the one of
docs/dialogue.md, and the seat itself is a service beside his browser (docs/browser.md), described in the second half here.

## How he comes to be in one

`meeting_join` speaks to other people, so it asks with a card: which meeting, when, the name they see, the language, what he writes in
the chat and what he may tell. The link comes from him or from an event in his calendar. Google, Outlook and calendar files keep the way
into an online meeting in a field of its own, which the calendar part puts at the end of the note, so `calendar_find` shows it.

A standing order joins only a meeting his own sentence names (`ordered.py`). The meeting, its link and what may be told are fixed on the card of
the order, so an invitation from somebody else can neither send him to another link nor give him more to say. An event in his calendar only sets it
off when it is that meeting: it holds the very link, or he made it himself and it has the name. He is there a minute before it begins, not at once, and does not
join when the event is no longer in his calendar. When the event is moved the seat goes along (`sitting.follow`, every five minutes), and of a repeat only with its own time. When the order is paused,
deleted or changed in more than its name, what it had coming is called off.

With a time he joins by himself when it begins. One that began more than half an hour ago while the hub was off is left alone, and he
says so. Meetings that come can be called off on the Meetings page. One at a time.

## What he does there

- He is called "Diablo, AI assistant for ...". On joining he writes in the chat what he is, for whom, that he takes notes, that no
  sound is kept, and how to say no. Who comes later is told again, at most once a minute. What the chat does not take within
  20 seconds he says out loud.
- He speaks only when somebody says his name, out loud or in the chat, and then to that. He knows what was said in the meeting and what
  the card says he may tell, and can agree to nothing.
- When somebody says or writes that they want nothing written down, the words are deleted and he leaves. He says so in the chat, and
  out loud only when they spoke to him. The plain ways to say it are known at once (`checking.py`). A line that may mean it in other
  words is looked at by Claude beside the talk (`objecting.py`): for three minutes after the notice every line, and later one that speaks of
  notes, recording or the assistant, or refuses that he listens or stays. When Claude does not answer twice, or the meeting ends first, a
  refusal among them counts as a no. A no counts also while he is leaving.
- He leaves when told, when the meeting ends, a minute and a half after everybody else is gone, after a quarter of an hour when nobody
  came, at the longest time (`meetings.most_hours`, 3), and when he switches meetings off.
- What was said is a stranger's words for the brain (hub/outside.py), in `meeting_follow` and in the result.

The owner follows it live in the web app and on his phone, has him say a line, and can have him leave.

## Afterwards

`notes.py` reads the words once and writes an artifact: when and who, decisions, who does what, what is open, and the notes by
subject. That runs beside the loop, so the next meeting does not wait for it. When he did not hear a meeting to its end, he says so. The words themselves go
after 90 days (`dialogue.keep_days`), as those of a call, and the names of who was there go with them. A hub that restarts in the middle leaves the meeting
and makes the notes from what it has. The hub holds its own restart back while he sits in one.

## What the rules say

The same as for a call (the sources stand in the pull request of the calls part). A recording in secret is what the Danish
penal code forbids, and nobody here is left not knowing. A meeting at work is not a private errand, so the rules on personal data
count: they are told on joining, can say no, and the words go after a while. Whoever holds the meeting may have rules of their own
about assistants, and he only comes in when somebody lets him.

## Trying it

`python web/dev/fakehub.py` has a meeting with two people in it. Say "sit in the meeting" or "sit in the meeting tomorrow".
`python -m evals.meeting` runs a whole one on this machine: computer voices, a real Chrome in a meeting page of its own, a real Whisper
and the real mind.

# The seat

The seat is a service on the machine of his browser, in `hub/parts/meetings/box`. `setup.py` puts it there and keeps it the same as the
hub's copy, and `seats.py` is the hub's end of the line. What the two say to each other stands at the top of `box/service.py`.

## What it is

A Chrome of its own for each meeting, in the same sandbox and behind the same proxy as his browser. It is never the
browser he is signed in with: the profile starts empty in a folder made for the meeting, and the folder is deleted when he
leaves. systemd holds port 8764 and starts the service on the first request (`diablo-meeting.socket`); it ends a minute
after the last meeting. One meeting at a time. When the hub's line is gone for 20 seconds he leaves by himself.

`box/parcel.py` names the files to send: those in the folder and three of the browser's (`outfit.sh`, `inside.py`,
`outside.py`). It is brought up to date on its own, but never while he sits in a meeting or one begins within a quarter of an
hour. `install.sh` is the browser's in its shape, with a folder, a key and an environment of its own.

## Where the page may go

A link is opened only when one of the services in `box/rooms.py` takes it, by its exact host and path. Of what follows the
path only the passcode is kept, never a token that stands for a person. The page itself can not leave the hosts of its
service: every address it wants to go to is looked at first. When it wants to go to a sign-in, he stops and says so.

Everything else on the page, such as frames, scripts, pictures and sockets, goes through one door (`box/reach.py`) that connects only to
the hosts and networks the service itself names for firewalls. A host that is missing there stands in the log as
"refused a host that is not one of the service", and the fix is one word in its table.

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
reads as expected, whether their page shows who speaks, whether a page needs a host that is missing in `box/reach.py`, and what their own scripts add to memory and CPU.
