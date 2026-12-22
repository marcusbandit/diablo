# Parcels

Diablo follows every parcel that shipping mail in any inbox names, and tells the owner when one moves.
Code: `hub/parts/parcels/parcels.py` (the store, the detector, the carriers, the telling), `hub/parts/parcels/panel.py` (brain
tools and the panel rows). Issue #190.

## Found in mail

The mail handler (docs/mail.md) hands every sorted mail to `parcels.on_mail`, in every inbox, the moment it is
sorted. Mail in Spam and mail sorted as promotions or newsletters is skipped.

- A carrier's own mail (GLS, PostNord, DHL, DAO, Bring, by the From domain) counts only when Gmail saw DMARC pass,
  so a lookalike asking for a customs fee never becomes a parcel.
- A shop's mail needs a tracking number it names itself and a carrier: a tracking link (Shipmondo, GLS, PostNord,
  DHL, Bring, DAO), or a labelled number (Sporingsnummer, Tracking number, Pakkenummer and the like) plus the carrier
  named in the text. Order, invoice and customer numbers are never taken. A shop mail that failed DMARC counts only
  when the sorter called it an order.
- The shop is the `fra`/`from` name in the subject or text, else the sender's name. The state comes from the
  subject, else the first lines of the body (shipped, on the way, out for delivery, ready for pickup, delivered,
  a delivery problem), and is shipped when they name none.

A carrier and number seen twice is one parcel; two numbers in one order are two parcels.

## Followed at the carrier

Every mail loop round calls `parcels.tick`. An open parcel is asked at its carrier when it was never asked or
`parcels.poll_seconds` (3600) ago, until it is delivered; after `parcels.give_up_days` (30) without a change it
is closed as stale, and a new mail about it opens it again.

| Carrier | How |
| --- | --- |
| GLS | the public track and trace JSON, no key |
| PostNord | the Track and Trace API with `DIABLO_POSTNORD_KEY` from local.env |
| DHL | the Shipment Tracking API with `DIABLO_DHL_KEY` from local.env |
| DAO, Bring | mail only |

A carrier without its key is never asked, and the parcel says so in `poll_error`. A state only moves forward,
a problem can come at any point before delivery, and a parcel moves on from a problem to anything.

## Telling the owner

Shipped, out for delivery, ready for pickup, delivered and a delivery problem are told; on the way only goes on
the timeline. Each is told once, three ways:

- a message in the app (`kind` `parcel`, hub/deliver.py) with the carrier's tracking link
- a card beside the orb on the desktop (a `screen` event): the shop, the state as the big figure, the timeline
- one bracket line in his next turn so Diablo says it, never on a locked screen or the standby, named once
  (`steps.spoken`) and given back when the turn fails

Nothing is told in `mail.quiet_hours`; the newest state waits for the morning and older ones are passed over.
`parcels_show` puts every open parcel on the desktop, a card each, or the central card with a section per parcel
past three. `parcel_forget` closes one for good. The Mail panel lists them with a Stop tracking button.

## State

`~/.local/state/diablo/parcels.db` beside mail.db (`DIABLO_PARCELS_DB` overrides): `parcels` (carrier, number,
shop, state, closed) and `steps` (the timeline, with when each was told and spoken). Tracking numbers and shops
live there and nowhere else. `parcels.enabled` switches it off.
