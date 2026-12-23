# Phone calls

`hub/parts/calls` has Diablo call somebody and do the talking. He says who and why, reads one card, and gets a short result when it
is over. The conversation itself is the one of docs/dialogue.md. The part is off until he signs in to a phone account on the Calls
page of the web app and turns it on there.

## One card for each call

`call_make` spends money, so it asks every time and no Always covers it. The card holds who, the number, why, the language, the longest time, the
highest price, the task, what may be told, what may be agreed to, and the first words. His yes is bound to exactly that: another number or one more
word is another card. What stands on the card is all the one on the line knows.

A standing order calls only when his own sentence names the person and the reason (`ordered.py`). The whole call is fixed on the card of the
order: number, task, what may be told and agreed to, the longest time and the highest price, next to the words of his it rests on. What the other one hears
as the reason has to stand in his sentence too when both are in one language. A run says when, and nothing else, so a mail that set it off never reaches the
call. It is only set off by somebody he named who is proven to be the one, or by his own machines (docs/orders.md). It calls once a day at most, between 8 and
21, and not at all once the call can cost more than he said yes to. A call that comes too early, too late or while the line is taken is made by
itself once it can, up to a day later. One that will not be made he hears about, and it does not count for the day.

The tool only writes a row, with the highest price and the price a minute set aside. The loop in `calling.py` takes it, dials, talks and hangs up, one call
at a time.

## Limits in code

- `numbers.py` calls ordinary Danish numbers of eight digits. Emergency numbers, short numbers and premium numbers (90) are refused. A
  number abroad is refused until he puts that one on his list, with what a minute costs.
- A key is only pressed when it says yes to nothing beyond what he may agree to (docs/dialogue.md).
- `calls.month_cap` is 5 euros. A call only begins when its highest price fits in what is left of the month. A call nobody knows the
  end of counts at its highest price, and so does one whose hang-up the phone company never confirmed. That one is let go again every
  half minute for an hour. A company of his own choice is counted in begun minutes.
- `calls.most_minutes` is 10. Diablo says goodbye before it, the line ends at it, and a hub that restarts in the middle ends what the
  one before it left open. When the hub stays away, the phone company drops the call by itself, since nobody answers its session
  timer. A phone company that ignores that timer is limited by the money on the account. A hub that goes down stops the ringing first,
  and holds its own restart back while a call goes on and until he heard what came of it.
- He hangs up on the Calls page from the moment the call waits. Switching calls off stops one nobody has answered yet. The account
  cannot be changed while a call goes on over it.

## Without an open port

The hub is only reachable on his own network, and stays that way. It opens one connection to the phone company itself, TLS on port
5061, and signs in over it (`sip/`). The sound goes out from the hub as SRTP and comes back the same way, so no router has to let
anything in. The other ways were worse: a media socket of a telephone API needs an address the company can reach, and a tunnel is
one more thing that can be open. It is plain Python and the libcrypto of the box, and takes 34 to 56 microseconds for 20 ms of sound.

## Phone companies

A company is one row in `providers.py`: a server, a price a minute, and whether the sound is encrypted. Their own pages, read on 22
December 2026, prices with Danish VAT:

| Company | A number a month | A minute, to a mobile | Papers | Sound |
|---|---|---|---|---|
| Zadarma | 4 € | 0.03 € | none listed for a Danish 32 number | encrypted |
| Mifon | 2.70 € | 0.092 €, and 0.034 € to begin | an address in Denmark | not encrypted |
| his own SIP account | | what he writes | | encrypted |

Zadarma is the one the page starts with: prepaid, a price limit for each minute, no monthly contract, and it sells calls by an assistant
itself. The voice comes on top, about 0.05 € a minute when he talks all the time. Speech to text is the Whisper of his own box.

To add one that speaks SIP, add a row. `phone()` in `calling.py` is the whole interface to a line: `check`, `dial` and `let_go`.

## What the other one is told

The first sentence says that he is an AI assistant, whom he calls for, that the conversation is written down and that no sound is
kept. It cannot be cut. When they want nothing written down, the words are deleted at once and he hangs up. The words go after 90
days (`dialogue.keep_days`).

What they say is marked as a stranger's words (hub/outside.py), in `call_follow` and in the result he is told.

## Trying it

`python web/dev/fakehub.py` has a made-up phone company that takes any password but `wrong`, and a restaurant that answers. Say "call
Restaurant Havnen". Nothing leaves the box. `tests/fakesip.py` is a phone company for the tests, with sound both ways.
