# Product scanning

hub/parts/products finds food by the number on its package, reads nutrition labels from photos, and logs what was eaten
of a product through the meal log (docs/meals.md). The app's page is app/app/scan.tsx, opened by the barcode button in
Meals. API: docs/api.md, Panels.

## The switch

It is a part of the hub like the others (docs/components.md): `components.products`, on unless set to off, and off with
the meals. In the app it is Settings, Meals, Scan products. Off, its routes answer 404 and the button in Meals is gone;
what was logged stays.

## The code

`codes.py` reads EAN-13, EAN-8, UPC-A, UPC-E and GS1 codes, and a QR code that is a GS1 Digital Link with a product
number in it (`https://example.com/01/05700000000011`). The check digit has to be right. What a scan says is untrusted
text: it is only searched for a number, and a link in it is never opened. Every symbol of one product comes out as the
same 8, 13 or 14 digits.

A number a shop makes up for food it packs itself (it starts with 02, 04 or 2) means another product in the next shop,
so it is only ever looked for among his own products.

## Where a product comes from

1. His own products, the table `products`. One he photographed or typed is never asked about again. One from the
   database is asked for again after 90 days, or after a day while it lacks numbers.
2. The product database, `products.source`: `openfoodfacts` or `off`. Only the product number goes out, at most 12 times a
   minute, under the 15 that Open Food Facts allows. It asks apps to say how to reach them; the setting
   `products.contact` holds that and is empty until the owner fills it in. `products.source_url` points at another
   server that speaks the same API. Another database is one function in `SOURCES` (`sources.py`).

Open Food Facts is open data under the ODbL, so the app names it on the product and links the product's page.

A product keeps its numbers for 100 g, 100 ml or one serving, as they were given. A number nobody knows is absent and
shows as Unknown, never as zero, and the page offers the label photo.

## A photo of the label

The model (`products.label_model`, `products.label_effort`) copies what is printed as text and converts nothing.
`label.py` turns that text into numbers: comma or point, kJ or kcal, sodium into salt, and the column for 100 g or
100 ml before the one for a serving. Figures that cannot be right together are marked for him to check. Nothing is
stored until he saves the form. `products.reader` picks who looks: `claude`, `api` for any provider with an
OpenAI-compatible API, or empty to follow `brain.backend` (hub/seeing.py, which reads meal photos too).

The label belongs to a product by itself when the photo follows a scan or shows a barcode, or when a name on it is
legible and fits at most one product he has. Otherwise the form asks "Which product does this nutrition label belong
to?" over the likely ones and the name field. A label whose name or barcode is another product's than the one scanned
is asked about too. A photo of only a barcode goes on as a scan.

## Logging

An amount in grams, ml, servings or packs becomes one food in a meal entry, with `product` its id and `unit: "ml"` when it is
measured in that. Its numbers are the label's, scaled, so the entry is not an estimate (`estimated` false, `from:
"product"`), and correcting its amount scales them again.

One code is taken at a time, and the same package has to leave the camera's picture before it counts again. The app sends
one `client_id` for one amount, so a retry logs once. Scanning something logged in the last 15 minutes says so.

The browser build has no live scanner: there he types the number or picks a photo.
