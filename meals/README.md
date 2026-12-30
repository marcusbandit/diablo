# mealcard

A small card on Hyprland's overlay layer that asks whether you have eaten. It shows how long it
has been since the last real meal you logged, what that meal was, and a text box. Type or dictate what
you ate and press Enter: the hub logs it and estimates the calories. Esc or Not yet closes it, and
a skip costs nothing.

- The card comes up once it is time to eat, then at most every `again_after_min` minutes (90), only
  inside `window` (09:00-01:00). The hub works that time out from your last real meal, when you got up
  and when you usually eat (`ask_from` in `GET /v1/meals`, docs/proactive.md); snacks and drinks do not count.
- It waits while you are in a voice call, dictating or talking to Diablo, and while a pushup card
  is up. A card the lock screen closes is not counted and comes back after you unlock.
- Words that are no food are not logged. They go to Milim as a message, and she answers out loud, or on
  your phone when the desk has to stay quiet.
- If the hub cannot be reached, the card keeps what you typed for the next one.
- The hub owns the meal log (`hub/parts/meals/meals.py`, `GET`/`POST /v1/meals` in docs/api.md), so
  saying "I just had a sandwich" to Diablo logs it too.

Settings live in `~/.config/mealcard/config.toml`: `again_after_min`, `window`,
`settle_min`, `poll_min`. The hub address and token come from
`~/.config/diablo/config.toml`.

    mealcard daemon     what systemd runs
    mealcard show       open the card now
    mealcard status     time since the last meal and when the next card comes

`./install.sh` links the command and the completions and enables `mealcard.service`.
`scripts/shots.sh` renders every state of the card to PNG without touching the screen.
