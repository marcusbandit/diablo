from ...part import Part, Uses, component
from .settings import SETTINGS

PART = Part(
    id="products",
    title="Product scanning",
    order=291,
    needs=(component("meals"),),
    settings=SETTINGS,
    tables=".store:TABLES",
    routes=".routes:router",
    keys=("products",),
    uses=(Uses("products.labels", "Nutrition labels", "products.label_model", "products.label_effort", beside="phone"),),
    doc="docs/products.md",
)
