# Purchases

Diablo and Milim can buy things for the owner, and only ever with his yes on the exact order. The
code is `hub/parts/purchases/purchase/`: one flow every shop shares (`flow.py`), the interface a shop
implements (`base.py`), and the shops themselves (`providers/`): Uber Eats, and any shop on the web through his own browser.

## The flow

1. **Find.** `purchase_search` asks one provider for offers and keeps them for an hour under short
   ids (`o1a2b3`), cheapest first by the estimated total. Offers over the per order cap are left out.
2. **Quote.** `purchase_quote` has the provider build a real cart and read the shop's own subtotal,
   fees and total. The hub then asks the owner itself, with an approval card: shop, merchant, items,
   total, delivery time and the quote id. The brain never writes the numbers he approves. A quote
   runs out after 10 minutes, and its question with it.
3. **Approval.** `purchase_confirm` refuses unless the question for that quote is answered by its
   yes option, after the quote was made, with the same quote id and total on the card. A standing
   approval (Always) never counts, and the card never offers one. An answer from his locked desk
   does not count either (the questions API refuses it), and a turn from his locked desk cannot
   call `purchase_quote` or `purchase_confirm` at all (hub/lockguard.py). Neither does one from a chat
   app: the card shows there as a line with a link to his own app (hub/chatapps.py).
4. **Place.** Just before paying, the cart is read again. A total or item list that moved is a new
   quote and a new question, never a silent charge. The per order and per day caps are checked
   again. The quote is claimed before the shop is called, so two calls cannot pay twice.
5. **Track.** A placed order becomes a task card (`purchase-<quote id>`). The hub's loop reads each
   open order once a minute and keeps the card true until it is delivered or cancelled, and gives
   up after four hours. `purchase_status` answers where an order is.

## Money, caps and records

- Money is whole minor units (øre) in ints, so an approved total compares exactly.
- Another currency is turned into kroner for the caps with the ECB's daily rates and 3% on top (`rates.py`). The card shows the shop's own amount with that beside
  it. A currency without a rate is not bought in.
- `DIABLO_PURCHASE_ORDER_CAP_KR` (default 300) and `DIABLO_PURCHASE_DAY_CAP_KR` (default 500) in
  `~/.config/diablo/local.env` on the hub. They are never in the repo.
- Every step, done or refused, is one JSON line in `audit.jsonl` beside the state in
  `~/.local/state/diablo/purchases` (`DIABLO_PURCHASE_STATE`): asked, quote_failed, over_cap,
  refused, expired, price_changed, placing, placed, failed, status.
- No card data exists anywhere in the hub. Uber Eats pays with the payment method its account holds, and the web shop with a card kept on
  the browser's own machine (docs/browser.md).
- These checks guard against mistakes, not against a brain set on faking a yes: the brain holds the
  hub token and a shell on the hub, and taps from the desk come in with that same token, so the hub
  cannot tell a real tap from a forged one by the caller alone.

## Uber Eats

`providers/ubereats.py`. Search is the food module's own read (`hub/parts/food/food.py`), so its
cache, captcha backoff and cheapest-total ranking hold. Dishes that name one of his dislikes are left
out: the taste profile's rules (`hub/parts/taste/taste.py`), plus whatever the brain passes in `avoid`
(English words also match their Danish menu names). A cart is a draft order on his account with
the item's choices filled in the way his past orders carry them (`group+0`, nested as
`group+0,option,child+0`); required choices he did not name get the cheapest option. The quote's
total comes from the checkout presentation (`eats_fare.total`). Placing reads the selected payment
profile at that moment and never keeps it.

The reads (search, menus, item choices, past and active orders) were checked against the live
site. Building a cart from the hub's plain HTTP client was answered with 401 while this was written,
so the cart, checkout and place calls are written against the shapes in his order history and have
not run end to end (#410).

## Any shop on the web

`providers/web.py` buys on the page that is open in Diablo's browser (docs/browser.md). There is no search over all shops: he finds the thing with a web
search, fills the cart with `browser_act` and goes on to the last page before paying. `purchase_quote` with provider `web` takes it from there, and
from there on it is code on the browser's machine that reads and presses.

- **Reading** (`hub/parts/browser/box/till.py`). The total, the currency, the things in the cart, the delivery, the address and a line about paying again later
  come off the page. Nothing is guessed: no total, two totals, a total that does not hold the shipping, a fee or the tax the page names, a number that can be read in two ways, an amount above the total and the discounts together, a pay button
  that names another amount, two pay buttons that do not send the same form, a currency that does not fit the country, more than 30 things or a page
  without https is an answer that says so, and he buys there himself. The tax in the total, a shipping total and a struck out price never pass for the total. What stands under "You may also like" is not in the cart.
- **The card** shows the shop, the items, the total, the delivery with the address, and where it is paid when that is a payment service. It says so when the items do
  not add up to the total, when the page shows no address, and it names every line with an amount that the total does not explain. His yes stands for a sum over all of that and over where the button sends the order.
- **Paying** (`box/shop.py`). The page is read again right before the press, and anything that moved asks again. His saved card is filled in, except its
  security code. A shop may lead on to a payment service, whose page is pressed on too when it wants the same sum. No page is pressed on twice, and nothing is
  pressed again after his card was typed in. Then the page is watched for the shop's own thanks, and only that counts as paid. A page with a
  button or link that pays, a field for a card, or a word about a payment that was declined or still waits has not said thanks.
- **His turn.** The security code, the bank's approval, a captcha, another total, or anything that is not understood after the press hands the page to him with
  a card. After his answer the page is read once more. He did not pay only when it is still the very page he said yes to, nobody pressed anything on
  it, sent it or went into a card frame there, and he answered the card with Not now. A total he accepted there himself is what counts against his caps.
- **Unclear.** An order that nobody can tell the end of, also after the hub went down in the middle of it, is marked so, counts against his caps, stands in
  `purchase_status` and is never tried again.

The number of the order is kept when the shop names one. There is no tracking after that.

`POST /v1/purchases/page` is how a session, whose tools run beside the hub, quotes and confirms on that page.

## Adding a shop

Drop one file in `hub/parts/purchases/purchase/providers/`. The registry finds every `Provider` subclass
with a `NAME` there; the flow, the tools and the charter stay as they are. An Amazon provider would
start like this:

```python
from ..base import Cart, Line, Offer, Placed, Provider, ProviderError, Status


class Amazon(Provider):
    NAME = "amazon"
    TITLE = "Amazon"
    WHAT = "things shipped to his home"

    def search(self, query, constraints):
        found = ...  # the shop's search, his session from a cookies file named in local.env
        return [Offer(title=p.title, merchant=p.seller, price=p.price, estimate=p.price + p.shipping,
                      ref={"asin": p.asin}) for p in found]

    def build_cart(self, offer, choices):
        cart = ...  # add to the cart, read the checkout's own totals
        return Cart(merchant=offer.merchant, lines=[Line(offer.title, choices.get("quantity", 1), cart.items)],
                    subtotal=cart.items, fees=[["Shipping", cart.shipping]], total=cart.total,
                    ref={"cart": cart.id})

    def refresh(self, cart):
        ...  # read the same cart's checkout again

    def place_order(self, cart):
        ...  # pay with the account's saved method; raise ProviderError when it says no
        return Placed(order_id=order.id, eta="Thursday")

    def order_status(self, order_id):
        return Status(state="on_the_way", step="Shipped")
```

`purchase_search` lists the new provider in its `provider` argument by itself. Write its tests with
a fake shop, the way `tests/test_purchase.py` does; never place a real order in a test.
