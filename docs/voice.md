# His voice: which provider says a line

Every spoken line, at the desk (voice/tts.py) and on the hub (hub/tts.py: the phone's speech and
Telegram voice notes), goes through the voices in the setting `tts.order`, first to last, until one
says it (hub/voices.py). The default order is `fish,cartesia,openai,kokoro,piper`.

- A cloud voice takes part only when it is set up. Fish Audio once a key is found, Cartesia or
  OpenAI when `tts_provider` names it. With no Fish key the order is what it was before Fish.
- A voice that fails hands the line to the next one. One that refuses for want of credits (a 402)
  is skipped for ten minutes at a time, on the desk and on the hub, and the hub tells Marcus once.
- On the desk the local voices always come after the cloud ones, whatever their place in
  `tts.order`: Kokoro when it is installed and the order names it, then Piper, always last. The
  hub has no local voice, so when every cloud voice fails the phone and Telegram get text.
- The acknowledgement bank (voice/phrases.py) and the lip sync tuner are made in the first set up
  cloud voice. Fish voices are kept apart from Cartesia ones (`fish-<voice id>` folders), so a
  switch never mixes two voices.

## Fish Audio

hub/fishaudio.py, model S3 Pro (`fish.model`, default `s3-pro`). One request per line on the
documented streaming endpoint with word timestamps, `POST /v1/tts/stream/with-timestamp`: raw 16 bit
PCM at 24 kHz and word times, so a line goes through the same splicing (docs/speech-switch.md),
captions and mouth as Cartesia's. The connection is kept alive between lines. Fish's Python SDK wraps
the same endpoint; plain httpx keeps the Pi's hub venv, which cannot install packages, and the ears
free of another dependency.

| Setting | Default | What it does |
| --- | --- | --- |
| `fish.api_key` | empty | the key; also `fish_api_key` in config.toml, `FISH_API_KEY`, or the keyring |
| `fish.voice_id` | `4ded85577e3243dcae310903d0ae75cc` | Diablo's Fish voice, a calm, measured British male |
| `milim.fish_voice_id` | `91f2fedea8bc4465a6c668b2776be809` | Milim's Fish voice; falls back to his while empty |
| `fish.model` | `s3-pro` | the Fish model |
| `fish.latency` | `balanced` | `low`, `balanced` or `normal` (best quality) |
| `tts.order` | `fish,cartesia,openai,kokoro,piper` | the order voices are tried in |

When the paid model refuses a line for want of credit (a 402), the line goes to Fish's free tier,
`s3-pro-free`, then `s2.1-pro-free` (fair use, no `low` latency), before any other voice. The paid
model is asked again every ten minutes, so the voice goes back to it by itself once the account has
credit. Free lines are logged under their own model at no cost, and are never kept in the clip cache
or the acknowledgement bank, so the paid voice never plays free-tier audio.

The key is looked up in that order: the hub setting, `fish_api_key` in
`~/.config/diablo/config.toml`, the `FISH_API_KEY` environment variable, then the desktop keyring:

```bash
secret-tool store --label "Diablo Fish Audio" service diablo account fish-audio
```

The voices were picked by scoring Fish library voices against each persona's Cartesia voice with
the same speaker encoder the ears use (resemblyzer), on the Cartesia voice's own sample and phrase
bank. Any Fish voice id works; the library is at fish.audio.

Danish and Japanese words keep the pronunciation lexicon's behaviour: each listed word or kana run
goes out as its own request with its language (`language` sets Fish's normalisation and alignment),
and is set into the line said in English, as on the Cartesia path.

### Usage

Fish bills UTF-8 bytes of text, about $15 per million on S3 Pro. Every line is logged as service
`fish`, unit `bytes`, priced at that list price (GET /v1/usage, docs/api.md). The hub reads the
account every five minutes: the wallet's credit left and what was topped up when the key may read it,
else the key's own spend limit (`GET /apikey/self`; Fish's default keys are scoped and cannot read
the wallet). Those are the limits the spend watch warns on. Fish is marked out only when every Fish model refuses a line.

### Setup

`.venv-voice/bin/python -m onboarding.onboard` has a Fish Audio step: it plays the voice's sample,
says what it costs, opens the API keys page, takes the key, says a test line with it and shows the
time to first sound and the credit left. Enter skips it. A key on an account with no API credit is
kept, and he speaks on the free tier until credit is added under API Billing.
