# Image Upload Policy (anti-scam)

Why this exists: on a marketplace, the cheapest fraud is a copied picture. A
seller who never had the goods lists a supplier's, a competitor's, or a
downloaded stock photo at a too-good price, collects payment or deposits off
platform, and vanishes. Photos also leak: EXIF GPS coordinates publish the
seller's home or shop location to every buyer, and a phone number or QR code
baked into a product photo steers the buyer off-platform where TradeFair's
protections (request signing, order records, dispute trail) no longer apply.

The rule, as decided for TradeFair:

> **Image uploads are blocked everywhere except the profile picture.
> Product photos can only be taken fresh with the camera in the app —
> never uploaded from the gallery, never linked from the web.**

## What each surface allows

| Surface | Allowed | Enforced by |
|---|---|---|
| Product/listing photos | Fresh camera JPEG only, taken in the app within the last 7 days. Max 6 per listing, 5 MB. A photo that matches (perceptual hash) another seller's listing photo is refused, as is one stamped by a desktop editor. | App offers no gallery path; server requires JPEG + a fresh camera timestamp, checks editor stamps and copied-photo hashes, and re-encodes the file (`app/core/uploads.py`). |
| Listing image links (`image_urls`) | **Removed.** Listings no longer accept or serve external URLs. | Field deleted from `ListingUpsert` (`extra="forbid"` rejects old clients loudly); the DB column is nulled on next save; payloads no longer carry an `images` key. |
| Profile picture | Camera **or** gallery — the one allowed upload. Re-encoded to a ≤512px JPEG, EXIF stripped, served from our storage. | `POST /auth/me/avatar`; `PATCH /auth/me` refuses external `avatar_url` links. |
| Storefront logo / cover | URL-only, unchanged (business identity, set by the owner; not user-generated product imagery). | Existing storefront validators. |
| Chat attachments | Voice notes only in the app today; no image sending exists to abuse. | — |

## How the server enforces "fresh camera photo"

The server cannot see which app or picker produced an upload, so it enforces
what is actually observable in the bytes:

1. **JPEG only** for product photos (what phone cameras produce; screenshots
   and downloads are PNG/WebP shaped and die here).
2. **A camera timestamp at most 7 days old** (`uploads.require_fresh_camera_capture`):
   read from the file's own EXIF (`DateTimeOriginal`) when present. Some phone
   pickers re-encode the file and drop its EXIF, so the app may send the
   capture time the camera result reported (`captured_at` form field) as a
   fallback. Timestamps more than a day in the future are also refused
   (clock-skew allowance both ways).
3. **Decode-and-re-encode before storage** (`uploads.clean_image`, Pillow):
   the image is fully decoded, orientation applied, longest edge capped at
   2000px, and saved fresh — so EXIF, GPS, ICC profiles, and any trailing
   junk never reach storage or buyers. A file that merely *starts* with JPEG
   magic bytes but does not decode is refused (415).
4. **Copied-photo detection** (`perceptual_hash`, migration `20261224_24`):
   each stored photo keeps a 64-bit dHash of its pixels. A new upload whose
   hash is within Hamming distance 6 of a photo on *another seller's* listing
   is refused (409) — recompressing, resizing or lightly cropping the copy
   does not help, because the hash sees the picture, not the file. The same
   seller reusing their own shot across their own listings stays allowed.
   Photos whose EXIF Software tag names a desktop editor (EXIFTool,
   Photoshop, GIMP…) are refused outright — phone cameras never write those.
5. The original guards stay: 5 MB cap, magic-byte type check, auth +
   `listings:manage` permission, public serving only while the listing (and
   shop) are visible. And every request — uploads included — must carry the
   request-signing lock (`REQUEST_SIGNING_REQUIRED` is on by default), so
   scripted abuse needs a real signed-in account, not an anonymous curl.

Deleting a photo (or replacing an avatar) deletes the stored file too.

### Honest limits

This is friction against casual copy-paste fraud, not cryptographic proof.
Someone determined can stamp a fresh EXIF date onto a *unique* photo copied
from the wider internet and pass every byte-level check above — no
server-side check on arbitrary bytes can distinguish that from a real camera
file. What now blocks the realistic fraud paths: the app offers **no gallery
path at all** for products (an honest seller cannot pick the wrong photo),
**no external links** (hotlinking a competitor's picture is impossible),
**copied-photo detection** (a photo already on another seller's listing is
refused however it was re-saved; editor stamps are refused too),
**stripped metadata** (no GPS leak, no baked-in off-platform contact survives
re-encoding *as metadata* — a number painted into the pixels still can), the
freshness window (stock photos and months-old gallery shots fail the normal
upload flow), and the **request-signing lock** now required by default
(scripted uploads need a real account's key). The definitive layer for the
remaining case is device attestation (Play Integrity / App Attest) proving
the upload came from the genuine app on a real device — tracked with the
store keys in `docs/LAUNCH_AND_KEYS.md`. Treat violation reports against
this baseline: a listing whose photo is provably someone else's is a
moderation case, and the stored re-encoded file is the evidence we keep.

## Endpoints

| Route | Notes |
|---|---|
| `POST /api/v1/businesses/{id}/listings/{product_id}/photos` | Multipart `file` (JPEG) + optional `captured_at` (ISO 8601). 201 `{id, url}`. 415 wrong type/undecodable, 422 no/stale/future capture time or editor-stamped, 409 at 6 photos or matching another seller's photo. |
| `DELETE /api/v1/businesses/{id}/listings/{product_id}/photos/{photo_id}` | Removes the row and the stored file. |
| `GET /api/v1/marketplace/photos/{photo_id}` | Public serve, only while listing + product + business are visible. |
| `POST /api/v1/auth/me/avatar` | Multipart `file` (JPEG/PNG/WebP ≤5 MB). Stores a stripped 512px JPEG, deletes the previous uploaded avatar, returns the updated user. |
| `GET /api/v1/auth/avatars/{key}` | Public serve of an uploaded profile picture. Keys are 48 hex chars; anything else 404s. |
| `PATCH /api/v1/auth/me` | `avatar_url` accepts only our own `/api/v1/auth/avatars/…` paths now — upload instead of linking. Provider pictures from sign-up (Google) are written server-side and unaffected; the verified provider picture also wins over any client-supplied one at OAuth sign-up. |

## Client behaviour

- Listing editor: "Take a fresh photo" opens the camera (permission asked at
  that moment). Photos attach to a *saved* listing, so save first, then
  photograph. Thumbnails show what buyers will see; × removes.
- Buyer profile: "Change photo" offers camera or gallery; the chosen picture
  is uploaded and shown immediately. Initials remain the fallback when a
  user has no photo.
- Server refusals are worded for traders ("Take a fresh photo…", "That photo
  is more than 7 days old…") and surface verbatim in the app's alert.

Implementation: `backend/app/core/uploads.py` (capture-time checks + Pillow
re-encode), `backend/app/modules/marketplace/{schemas,service,router}.py`,
`backend/app/modules/auth/{schemas,service,router}.py`,
`frontend/src/utils/photos.ts`, `frontend/src/services/api.ts`
(`uploadListingPhoto`, `deleteListingPhoto`, `uploadAvatar`),
`frontend/src/screens/market/MyListingsScreen.tsx`,
`frontend/src/screens/market/BuyerProfileScreens.tsx`.
Tests: `backend/tests/test_image_policy.py`, plus the photo flow in
`backend/tests/test_marketplace.py`; `frontend/src/utils/__tests__/photos.test.ts`.
