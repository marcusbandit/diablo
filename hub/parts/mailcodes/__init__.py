from ...part import Loop, Part, component

PART = Part(
    id="mailcodes",
    title="Codes from mail",
    order=100,
    needs=(
        component("mail"),
    ),
    loops=(Loop("mail codes", "...mailcodes:run"),),
    offers={"mailcode": "...mailcode", "mailcodes": "...mailcodes"},
    doc="docs/mail.md",
)
