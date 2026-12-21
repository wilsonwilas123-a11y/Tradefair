# How TradeFair earns, and what is built

TradeFair is free to use. No third-party display ads, ever. Revenue streams, and their state:

## 1. Paystack payments with a platform fee: built
* Seller: `PUT /businesses/{id}/payout-account` `{bank_code, account_number}` (owner only; `GET /payments/banks` lists
  banks). The account number goes to Paystack, which returns a **subaccount**; TradeFair keeps the subaccount code, bank
  name and last 4 digits only.
* Buyer: after the seller approves an order, `POST /marketplace/orders/{id}/pay` returns an `authorization_url` to open.
  The request to Paystack carries `subaccount`, `transaction_charge` (TradeFair's fee, flat, in kobo) and
  `bearer: "subaccount"` so the seller's side bears Paystack's processing fee and TradeFair's fee is not reduced by it.
* Fee: `PLATFORM_FEE_BPS` (default 1%) clamped between `PLATFORM_FEE_MIN_MINOR` (₦50) and `PLATFORM_FEE_MAX_MINOR`
  (₦1,000), never more than the payment. All three are environment settings.
* Confirmation: `POST /webhooks/paystack` checks the `x-paystack-signature` (HMAC-SHA512 of the raw body with your secret
  key). A `charge.success` is believed only if the reference is ours and the amount and currency match; it is applied
  **once** even if Paystack retries. `POST /marketplace/payments/{reference}/verify` does the same check by asking
  Paystack, for the buyer returning from the payment page.
* Books: if the order is already a sale, the payment is added to that invoice; otherwise it is put on the invoice when the
  seller completes the order. If recording ever fails, the payment is flagged `ledger_status: failed` (money arrived, a
  person must look) and shows in `GET /admin/payments/summary`.
* TradeFair never holds the money. Set the live key and the dashboard webhook URL; without a key, pay routes answer 503.
* Not built: Pay with OPay / PalmPay (needs their merchant agreements first).

## 2. Business Tools & Partner Perks: built
Admin adds offers (`POST /admin/perks`, https links only). Users see them only in the optional **Tools & perks** screen
(`GET /perks`, with a plain disclosure that TradeFair may earn a commission). The link is released only when someone taps
(`POST /perks/{id}/click`), which records the click so partner commissions can be reconciled (`GET /admin/perks/stats`).
No pop-ups, no banners.

## 3. Delivery commissions: framework only
The partner registry, signed status callbacks, charges and monthly billing exist (see `docs/MARKETPLACE.md`). Shipbubble,
Sendbox, Kwik, Gokada and GIG are **not connected**: each needs its API documentation, keys and commercial terms. The
per-delivery fee model is flat + basis points of the order.

## 4. Bandwidth-sharing SDKs (anyIP, PacketSDK): not integrated, on purpose
What is built: a consent record (`GET /me/consents`, `PUT /me/consents/{kind}`), append-only, storing the choice and the
wording version, so any such feature has an audit trail and an off switch. What is not built: the SDKs themselves, and a
consent screen, because a screen that asks for consent to something that does not run would be dishonest.

Reasons to decide before integrating (see the project notes in the chat for detail):
* These SDKs route other people's internet traffic through the user's phone and IP address. The user, not the customer of
  the proxy network, is the address that website operators and, in an abuse case, investigators see.
* Both app stores restrict or reject apps that turn devices into proxy nodes; Google Play's device and network abuse policy
  is the one to read before shipping.
* Nigerian data law (NDPR) expects consent to be freely given and specific. Making a feature ("Advanced AI Business
  Insights") depend on saying yes weakens that. The insights built so far are free and should stay free.
* "Foreground only" has to be enforced in code and checked on a real device, and the vendor's SDK is closed source.
* At the scale in the plan (1M users) one bad incident is a reputation problem for a trust-based product.
