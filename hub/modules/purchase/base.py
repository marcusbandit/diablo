"""What a shop has to do to be bought from: the provider interface every service implements.

A provider is a class in hub/modules/purchase/providers/ that subclasses Provider and sets NAME. The
registry finds it there by itself, so adding a shop never touches the flow. Money is always whole
minor units (øre for kroner) in ints, never floats, so a total compares exactly.

    search(query, constraints)  -> [Offer]   what he could buy, cheapest sensible first
    build_cart(offer, choices)  -> Cart      a real cart with the checkout's own subtotal, fees and total
    refresh(cart)               -> Cart      the same cart read again just before paying
    place_order(cart)           -> Placed    pays with the payment method saved on his account there
    order_status(order_id)      -> Status    where the order is now
    discard(cart)                            drops a cart that will not be bought, best effort

A provider never sees, keeps or sends card data: it pays with what the account at the shop already
holds. It raises ProviderError with a line the owner can hear when the shop says no.
"""

from dataclasses import dataclass, field

from ... import owner

ORDER_STATES = ("placed", "preparing", "on_the_way", "delivered", "cancelled", "unknown")
FINISHED = ("delivered", "cancelled")


class ProviderError(RuntimeError):
    pass


@dataclass
class Offer:
    title: str
    merchant: str
    price: int
    estimate: int
    currency: str = field(default_factory=owner.currency)
    detail: str = ""
    eta: str = ""
    ref: dict = field(default_factory=dict)


@dataclass
class Line:
    title: str
    quantity: int
    price: int
    options: list = field(default_factory=list)


@dataclass
class Cart:
    merchant: str
    lines: list
    subtotal: int
    fees: list
    total: int
    currency: str = field(default_factory=owner.currency)
    eta: str = ""
    ref: dict = field(default_factory=dict)


@dataclass
class Placed:
    order_id: str
    eta: str = ""
    known: bool = True


@dataclass
class Status:
    state: str
    step: str = ""
    eta: str = ""


class Provider:
    NAME = ""
    TITLE = ""
    WHAT = ""

    def search(self, query, constraints):
        raise NotImplementedError

    def build_cart(self, offer, choices):
        raise NotImplementedError

    def refresh(self, cart):
        raise NotImplementedError

    def place_order(self, cart):
        raise NotImplementedError

    def order_status(self, order_id):
        raise NotImplementedError

    def discard(self, cart):
        return None
