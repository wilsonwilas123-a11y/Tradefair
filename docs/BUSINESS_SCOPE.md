# Business-wide and branch-scoped records

**Business-wide** (no branch column): customers, suppliers, supplier bills,
product catalogue. Any member of the business with the matching permission sees
them, including a member assigned to one branch. No outsider does: every query
filters on `business_id`, and non-members get 404.

Receiving a bill into stock names a branch, which is validated against the
business; the bill itself stays business-wide.

**Branch-scoped:** records carrying `branch_id`, such as sales, stock movements
and expenses. A branch-assigned member is confined to that branch by the server;
a `branch_id` supplied by the client cannot widen it.

## Invitation codes

An owner can create a code (`by_code: true`) instead of inviting an email or
phone. It is 12 random characters, shown once, stored hashed, single-use, valid
for 7 days and revocable. Five wrong codes in 15 minutes lock the account's
attempts (20 per network address).

The code is a bearer credential: whoever holds it can join with that role.

Staff who joined by code can use that business's workspace without a verified
phone number. This does not apply to any other business or to creating one.


## Reports

Reports need `reports:read` (the customer statement needs `financials:read`).
They are read-only, exclude voided records and honour a member's branch. Supplier
bills are business-wide, so payables aging never takes a branch.
