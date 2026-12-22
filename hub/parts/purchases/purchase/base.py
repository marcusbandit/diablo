"""What a shop has to do to be bought from: the provider interface every service implements.

A provider is a class in hub/parts/purchases/purchase/providers/ that subclasses Provider and sets NAME. The
registry finds it there by itself, so adding a shop never touches the flow. Money is always whole
minor units (øre for DKK) in ints, never floats, so a total compares exactly.

    search(query, constraints)  -> [Offer]   what he could buy, cheapest sensible first
    build_cart(offer, choices)  -> Cart      a real cart with the checkout's own subtotal, fees and total
    refresh(cart)               -> Cart      the same cart read again just before paying
    place_order(cart)           -> Placed    pays with the payment method saved on his account there
    order_status(order_id)      -> Status    where the order is now
    discard(cart)                            drops a cart that will not be bought, best effort
    finish(cart)                -> Placed    how an order ended that he had to pay for himself, or None when he did not pay

A provider with OPEN_PAGE set buys what is in the cart on the page that is open in Diablo's browser, so its quote needs no offer.

A provider never sees, keeps or sends card data: it pays with what the account at the shop already
holds. It raises ProviderError with a line the owner can hear when the shop says no.
"""

from dataclasses import dataclass, field

ORDER_STATES = ("placed", "preparing", "on_the_way", "delivered", "cancelled", "unknown")
FINISHED = ("delivered", "cancelled")


class ProviderError(RuntimeError):
    pass


class Bought(ProviderError):
    """The shop says the order went through already, so buying it again would be a second one."""


class HisTurn(Exception):
    """The shop wants something only he can give, so the order waits for him. `pressed` says whether the button that pays was used, and
    `cart` is what it costs now when that is not what he said yes to."""

    def __init__(self, why, pressed=True, cart=None):
        super().__init__(why)
        self.pressed, self.cart = pressed, cart


@dataclass
class Offer:
    title: str
    merchant: str
    price: int
    estimate: int
    currency: str = "DKK"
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
    currency: str = "DKK"
    eta: str = ""
    ref: dict = field(default_factory=dict)
    note: str = ""
    worth: int = 0
    to: str = ""
    adds: bool = True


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
    OPEN_PAGE = False
    TRACKS = True

    def ready(self):
        """Why he cannot buy there now, or nothing."""
        return ""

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

    def finish(self, cart):
        raise NotImplementedError

    def hand_over(self, cart, turn, why=""):
        """Asks him to do the rest himself. What the brain hears."""
        raise NotImplementedError
