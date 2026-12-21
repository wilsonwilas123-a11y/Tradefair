# Marketplace, orders and business intelligence

## Discovery (public, no sign-in)
`GET /marketplace/listings` searches published products (`q`, `category`, `state`, `city`,
`seller_code`, `min_price`, `max_price`, `wholesale`, `in_stock`, `sort`, `limit`, `offset`).
Also `/marketplace/listings/{id}`, `/marketplace/categories`, `/marketplace/sellers` and
`/marketplace/sellers/{seller_code}`.

A listing is visible only while the listing is published, the product is active and the
shop's storefront is discoverable. Buyers see a retail price, wholesale tiers and an
`in_stock` flag, never cost, exact stock or branches.

## Selling
Owners (or staff with `listings:manage`) publish a product with
`PUT /businesses/{id}/listings/{product_id}`: description, minimum order, up to 6 https image
links and wholesale tiers ("from 10 units, ₦X each"; prices may not rise with quantity).
`DELETE` unpublishes. New permissions: `listings:manage`, `orders:manage`; owners hold all.

## Orders
Buyer: `POST /marketplace/orders` (one seller per order; best wholesale tier applies; stock
checked), `GET /marketplace/orders`, `.../{id}`, `.../{id}/invoice`, `POST .../cancel`
(only while requested), `POST .../received` (after shipping).
Seller: `GET /businesses/{id}/orders`, then `POST .../approve|reject|ship|complete|cancel`.
Status flow: requested → approved | rejected; approved → shipped → completed; approved or
shipped → cancelled by the seller.

**Approving is a promise, not a sale.** It checks the shelf (409 if short) and writes nothing to the
ledger. **Completing is the sale:** `POST .../complete` (optional body `{"paid_method": "cash|transfer|card|other"}`)
creates the invoice and stock movements in the seller's books using the same sales code as the till, with
the buyer as a customer. Without `paid_method` the invoice is unpaid and shows in debts; with it, it is
paid in full. If stock ran short since approval, completion refuses (409) and the order stays put. The buyer's
"received" button records an acknowledgement in the history but leaves the order `shipped` until the seller
completes it. Cancelling before completion never touches the books. Payment collection stays outside TradeFair.
Branch-assigned staff cannot handle orders, because orders are business-wide.

## Photos
`POST /businesses/{id}/listings/{product_id}/photos` (multipart `file`, JPEG/PNG/WebP, up to 5 MB, 6 per
listing; the product must be published first), `DELETE .../photos/{photo_id}`. Photos are served from
`GET /marketplace/photos/{id}` and only while the listing is publicly visible. Listings return
`photos: [{id, url}]`. Files live under `UPLOAD_DIR`.

## Business intelligence (`reports:read`)
`/businesses/{id}/insights/` `demand`, `stock-forecast`, `profit`, `purchasing`.
All plain arithmetic on recent sales: a forecast is average daily sales over the window, days of
cover is on hand divided by that rate, and a purchase suggestion is `rate × (lead time + cover days)
− on hand`. Each line returns its inputs and a reason.

## Not built
Chat, market intelligence (recommended markets, route planning) and partner integrations
(delivery, banking) are not part of this change.

## Chat (added)
`/chat/conversations` (start with `{"seller_code"}`; one thread per buyer and shop), `.../messages`
(text, product share, file, voice note: m4a/mp3/ogg/webm/aac, kind `voice`), `.../read`, `.../attachments` (multipart), `/chat/attachments/{id}`,
and a websocket at `/chat/ws` (send `{"type":"auth","token":...}` first). An order opens a
deal room that narrates each status change. Sellers see threads for businesses where they are the
owner or hold `orders:manage` without a branch pin. Attachments: JPEG, PNG, WebP, PDF or audio up to 5 MB, the
file's bytes must match its type, stored under `UPLOAD_DIR` and served only to participants. 30
messages a minute per user. Live push is per process; the app also polls, so a missed push is only a
delay.

## Market intelligence (added)
There is no external price feed. Traders add markets (with coordinates) and report prices
(`/markets`, `/markets/{id}/prices`). `GET /businesses/{id}/market-intel/recommendations` ranks markets by
estimated landed cost for a product: the **median** of recent reports (one wild report cannot move it),
plus round-trip transport if you give an origin and `cost_per_km_minor`. Each market shows how many
reports it rests on and a confidence level. Distance is straight-line × 1.3, stated in the response.
`POST .../shopping-plan` picks the cheapest reported market per item and orders one route through them.
Quality depends entirely on how many traders report; with no reports it says so rather than guessing.

## Partners (added)
Platform admins add partners (`/admin/partners`; the webhook signing secret is shown once). Owners enable
a partner for their business, sellers request a delivery for an approved order, and the partner reports
progress to `POST /partners/{slug}/webhook`, signed with HMAC-SHA256 over `<timestamp>.<raw body>` (header
`X-TradeFair-Timestamp`, `X-TradeFair-Signature`, 5-minute window). Pickup marks the order shipped; delivery
accrues one charge (flat fee + basis points of the order total) that a business and the admin can see per
month, and the admin moves from accrued → invoiced → paid. `kind: "bank"` partners can be registered and
enabled, but no money movement exists yet.
These are generic: no real partner's API is connected. A real integration needs that partner's contract
and an adapter that calls them when a delivery is requested.

## App screens
Buyers (role "Buy from businesses") land in `MarketHome`: search products or sellers, filter (wholesale,
in stock, category, sort), open a product (`ListingDetail`: photos, wholesale tiers, live total, order
request, message seller) or a storefront (`SellerPage`), then follow `MyOrders` and `OrderDetail` (cancel
while waiting, "I received it" once shipped) and `Messages`. Business accounts get the same screens from
Home ("Browse marketplace") plus the seller side: `SellerOrders` (approve, decline with a reason, ship,
complete and record the sale with how it was paid, cancel), and `MyListings` / `ListingEditor` (publish,
description, minimum order, wholesale tiers). Not in the app yet: photo upload, quotes, delivery requests,
market prices.
