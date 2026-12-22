# Pictures and videos

Diablo makes a picture or a short video when the owner asks for one. The part is `hub/parts/pictures`. What he makes is an
artifact of the kind `image` or `video` (docs/artifacts.md), so a change to it is a new version and the old one stays.

## Off until it is switched on

The Pictures page of the web app shows the models with their price, the daily limit and one button. Without a key it
asks for the OpenRouter one first. Until the button is pressed no tool for it is offered to the brain. Only a device the
owner approved may switch it on or change a model or the limit; the hub's own token may only switch it off.

| Setting | Default |
|---|---|
| `pictures.use` | `off` |
| `pictures.model` | Nano Banana 3 on OpenRouter |
| `pictures.video_model` | Gemini Omni 1.2 Flash on OpenRouter |
| `pictures.day_cap` | 2 dollars a day, pictures and videos together |

## Models and prices

`catalog.py` lists the models with the provider's own list price and the day it was read. OpenRouter makes pictures and
videos, Gemini pictures only: its video is the answer to one long call, which a restart of the hub would lose after it was
paid. OpenAI is left out, since its documentation gives no price for one picture and its video API is closed.

A picked model whose provider lost its key gives way to the first one that has a key.

## Money

- Every job is a row in `pictures_jobs`, written before the provider is called, with its price set aside. Two calls at once
  cannot pass the limit together.
- What OpenRouter says a call cost replaces the list price afterwards.
- A call that got no answer counts at its list price and is never tried again by itself.
- Each call is in Usage under its provider, also one that was cut off.
- A picture within the limit is made without asking. A video asks first, with its price, length and model on the card, and the version of the
  picture it starts from. When that picture changed after the yes, it asks again.
- Nothing is made over the limit, not even with a yes.

## A video takes its time

The provider gives an address to ask at. It is stored with the job, and a loop asks every ten seconds until the video is
there, so a restart only makes it later. It then comes to him as a message with the video on it. One that is under way
comes home after he switches the part off too. After three hours, and at least one hour of asking since the hub started, he is
told that it did not come.

## People in his photos

`safety.py` holds these:

- A sexual request is refused before anything is sent.
- Claude looks at a photo of his with the request before the provider gets it, and at the result beside the photo after. A real
  person must not do, wear or be anywhere they were not. When Claude cannot look, the photo is not used.
- No video is made from a photo with a person in it.
- A picture made from a photo is marked `photo`, and `person` once a person was seen in it. Every change to it keeps the marks, also when it
  became a drawing: it gets the same looks, no video is made from one with a person, and it stays hidden from a desk on stream.

## Where they show

The bytes are in the database (`artifact_media`), so the standby and the nightly copy have them and the 90 day cleanup of
uploads does not touch them. `GET /v1/files/{id}` serves them. A picture is an `image` block in the reply, which every app and
chat app already draws. A video is an `artifact` block with `file`; the web app plays it, Telegram gets it as a video, and
the phone app shows its card.

## Trying it for nothing

`web/dev/fakehub.py` has a made up provider. "Draw a fox in the snow", "make the fox smaller" and "make a video of it" all
work there. The tests put their own provider in the place of `providers.client`.
