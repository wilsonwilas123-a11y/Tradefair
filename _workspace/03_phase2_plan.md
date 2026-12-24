# Phase 2 — Price history and Trending

## Existing code to extend

- Market reports: `backend/app/modules/markets/models.py`
- Market intelligence: `backend/app/modules/markets/router.py`, `service.py`
- Existing market UI: `frontend/src/screens/market/MarketIntelScreen.tsx`
- Existing recommendation feed: `backend/app/modules/recommendations/service.py` and `/recommendations/feed`
- Existing frontend recommendation types/API: `frontend/src/services/api.ts`

## Backend

- Add an explicit public price-history response that aggregates existing `market_price_reports`.
- Group daily or by newest reports within a configurable 7/30/90-day window.
- Return:
  - median price in NGN minor units
  - lowest/highest observed prices
  - report count
  - newest source timestamp
  - source date
  - confidence
  - thin-data reason
- Do not invent external market prices.
- Preserve existing `/markets/{market_id}/prices` behavior.
- Add focused tests for exact matching, thin data, windows, source dates, and no cross-market mismatch.
- Label existing buyer recommendation feed as Trending; no new recommender math.

## Frontend

- Extend the existing Where to Buy / MarketIntel screen with a price-history section.
- Wire the authenticated buyer Marketplace Feed's Trending section to `GET /recommendations/feed`.
- Show source/fallback reason and “thin data” copy instead of fake prices.
- Keep preview listings separate and label only real trending names as live.
- No AdMob, KYC, payments, AI, wallet, escrow, or admin changes.

## Verification

- Backend: py_compile and focused market/recommendation pytest.
- Frontend: npm run type-check.
- QA: source-date copy, thin-data states, no invented prices, and 320–430dp layout.
