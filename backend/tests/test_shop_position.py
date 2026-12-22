"""Shop position, site fields, and the location autocomplete.

Two things are being guarded here.

The first is a form rule: a trader who says "Inside Market" but names no market has described a shop
nobody can find, and the setup screen would otherwise save that happily and blame the next person who
reads the record.

The second is the autocomplete's *matching*. The marketplace search uses `%term%` on purpose, but a
completion list that contains every name merely holding the letters is noise at the exact moment it is
meant to save a thumb — and `%` typed into a completion box must stay a literal character, not become a
wildcard.
"""

from httpx import AsyncClient

from tests.trade_support import headers, new_business, register_verified  # noqa: F401


async def _owner(client: AsyncClient) -> str:
    return (await register_verified(client, phone="08067330001", email="pos@e.ng", full_name="Position Trader"))["access_token"]


# ---------------------------------------------------------------- the create rule

async def test_inside_market_requires_a_market_name(client: AsyncClient) -> None:
    tok = await _owner(client)
    res = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Lekki Roasters", "category": "provisions", "operating_type": "retailer",
        "state": "Lagos", "city": "Ikeja", "shop_position": "inside_market"})
    assert res.status_code == 422, res.text
    assert "market" in res.text.lower(), res.text


async def test_a_shop_inside_a_market_keeps_the_market_and_drops_the_street(client: AsyncClient) -> None:
    """Switching position in the form leaves the old field in state. Storing both would make the
    record contradict itself, so the irrelevant one is cleared rather than rejected."""
    tok = await _owner(client)
    res = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Computer Roasters", "category": "electronics", "operating_type": "retailer",
        "state": "Lagos", "city": "Ikeja", "shop_position": "inside_market",
        "market_name": "Computer Village", "street_name": "Obakata Crescent",
        "line_block": "  Line 4, Shop B12  "})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["shop_position"] == "inside_market"
    assert body["market_name"] == "Computer Village"
    assert body["street_name"] is None, "both a market and a street were stored"
    assert body["line_block"] == "Line 4, Shop B12", "the free-text shop number was not trimmed"


async def test_a_shop_on_a_street_requires_the_street(client: AsyncClient) -> None:
    tok = await _owner(client)
    res = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Roadside Provisions", "category": "provisions", "state": "Lagos", "city": "Yaba",
        "shop_position": "along_road"})
    assert res.status_code == 422, res.text
    assert res.json()["detail"][0]["msg"].count("street") == 1


async def test_street_and_road_positions_persist_their_names(client: AsyncClient) -> None:
    tok = await _owner(client)
    for position, street in (("on_street", "Adeniyi Jones"), ("along_road", "Lekki-Epe Expressway")):
        res = await client.post("/api/v1/businesses", headers=headers(tok), json={
            "name": f"Shop {position}", "category": "provisions", "state": "Lagos", "city": "Ikeja",
            "shop_position": position, "street_name": street})
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["street_name"] == street and body["market_name"] is None


async def test_unknown_shop_position_is_refused(client: AsyncClient) -> None:
    tok = await _owner(client)
    res = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Odd Shop", "category": "provisions", "shop_position": "underwater",
        "market_name": "Nowhere"})
    assert res.status_code == 422, res.text


async def test_no_position_still_accepts_a_plain_free_text_site(client: AsyncClient) -> None:
    """Businesses registered before these columns exist, and clients that have not been updated, must
    keep working: absence of position is not an error, it is the legacy single-line address."""
    tok = await _owner(client)
    res = await client.post("/api/v1/businesses", headers=headers(tok), json={
        "name": "Legacy Shop", "category": "provisions", "state": "Lagos", "city": "Ikeja",
        "address": "12 Awolowo Road, Ikeja"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["shop_position"] is None and body["market_name"] is None
    assert body["address"] == "12 Awolowo Road, Ikeja"


# ---------------------------------------------------------------- the update rule

async def test_changing_position_clears_the_field_it_makes_stale(client: AsyncClient) -> None:
    tok = await _owner(client)
    biz = await new_business(client, tok, "Migrating Shop")
    created = await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
        "shop_position": "inside_market", "market_name": "Tejuosho Market"})
    assert created.status_code == 200, created.text
    assert created.json()["market_name"] == "Tejuosho Market"

    moved = await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
        "shop_position": "on_street", "market_name": "Tejuosho Market", "street_name": "Toy Street"})
    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert body["street_name"] == "Toy Street"
    assert body["market_name"] is None, "the old market name outlived the position change"


async def test_an_unrelated_update_does_not_disturb_the_site(client: AsyncClient) -> None:
    """A partial PATCH must not re-derive the site from defaults and wipe a stored market name."""
    tok = await _owner(client)
    biz = await new_business(client, tok, "Sticky Shop")
    await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
        "shop_position": "inside_market", "market_name": "Bodija Market"})
    res = await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={"currency": "NGN"})
    assert res.status_code == 200, res.text
    assert res.json()["market_name"] == "Bodija Market"


# ---------------------------------------------------------------- the autocomplete

async def test_suggest_needs_only_a_signed_in_user(client: AsyncClient) -> None:
    """It is called from business setup, before any business exists. A business-scoped guard would 403
    the one screen that uses it."""
    res = await client.get("/api/v1/locations/suggest", params={"q": "Ik"})
    assert res.status_code == 401, res.text

    tok = await _owner(client)
    res = await client.get("/api/v1/locations/suggest", params={"q": "Ik"}, headers=headers(tok))
    assert res.status_code == 200, res.text


async def test_suggest_is_a_prefix_match_not_a_substring(client: AsyncClient) -> None:
    tok = await _owner(client)
    await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Ikeja Goat Shop", "city": "Ikeja", "state": "Lagos", "latitude": 6.6018, "longitude": 3.3515})
    await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Thick Ikeja", "city": "Ikeja", "state": "Lagos", "latitude": 6.60, "longitude": 3.35})

    res = await client.get("/api/v1/locations/suggest", params={"q": "Ike"}, headers=headers(tok))
    assert res.status_code == 200, res.text
    labels = [row["label"] for row in res.json()]
    assert "Ikeja Goat Shop" in labels
    assert "Thick Ikeja" not in labels, "the completion list matched anywhere in the name, not at the start"


async def test_suggest_treats_a_typed_wildcard_as_a_literal(client: AsyncClient) -> None:
    """`%` in a completion box must not turn into a wildcard and return the whole table."""
    tok = await _owner(client)
    await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Normal Market", "city": "Lagos", "state": "Lagos", "latitude": 6.5, "longitude": 3.4})
    for term in ("%", "_", "100%"):
        res = await client.get("/api/v1/locations/suggest", params={"q": term}, headers=headers(tok))
        assert res.status_code == 200, res.text
        assert "Normal Market" not in [r["label"] for r in res.json()], f"{term!r} behaved as a wildcard"


async def test_suggest_includes_names_traders_typed_not_only_mapped_markets(client: AsyncClient) -> None:
    """The point of the field: most markets are on nobody's map. The names come from other traders."""
    tok = await _owner(client)
    await new_business(client, tok, "Otefan Trader")
    res = await client.get("/api/v1/locations/suggest", params={"q": "Ote"}, headers=headers(tok))
    assert res.status_code == 200, res.text
    assert res.json() == []  # nothing typed yet

    biz = (await client.get("/api/v1/businesses", headers=headers(tok))).json()[0]
    await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
        "shop_position": "inside_market", "market_name": "Otefanic Park Market"})
    res = await client.get("/api/v1/locations/suggest", params={"q": "Ote"}, headers=headers(tok))
    labels = [r["label"] for r in res.json()]
    assert "Otefanic Park Market" in labels, labels


async def test_suggest_returns_location_words_and_nothing_else(client: AsyncClient) -> None:
    """No business identity, no shop number, no contact detail — a completion list must not become a
    directory of individual traders."""
    tok = await _owner(client)
    biz = await new_business(client, tok, "Private Shop")
    await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
        "shop_position": "inside_market", "market_name": "Secret Gate Market", "line_block": "Line 9, Shop Z4"})
    res = await client.get("/api/v1/locations/suggest", params={"q": "Secret"}, headers=headers(tok))
    rows = res.json()
    assert [r["label"] for r in rows] == ["Secret Gate Market"]
    assert set(rows[0].keys()) == {"kind", "label", "state", "city", "uses"}, rows[0]
    assert "Z4" not in res.text and "Private Shop" not in res.text


async def test_suggest_filters_by_position_and_state(client: AsyncClient) -> None:
    tok = await _owner(client)
    biz = await new_business(client, tok, "Kano Trader")
    await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
        "state": "Kano", "shop_position": "on_street", "street_name": "Nassarawa GRA Road"})

    streets = await client.get("/api/v1/locations/suggest",
                               params={"q": "Nass", "kind": "street"}, headers=headers(tok))
    assert [r["label"] for r in streets.json()] == ["Nassarawa GRA Road"]
    assert streets.json()[0]["kind"] == "street"

    markets = await client.get("/api/v1/locations/suggest",
                               params={"q": "Nass", "kind": "market"}, headers=headers(tok))
    assert markets.json() == [], "a street name was offered as a market"

    elsewhere = await client.get("/api/v1/locations/suggest",
                                 params={"q": "Nass", "state": "Lagos"}, headers=headers(tok))
    assert elsewhere.json() == [], "the state filter was ignored"


async def test_suggest_ranks_the_commonest_name_first_and_caps_the_list(client: AsyncClient) -> None:
    tok = await _owner(client)
    for i in range(3):
        biz = await new_business(client, tok, f"Busy Trader {i}")
        await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={
            "shop_position": "inside_market", "market_name": "Popular Market"})
    await client.post("/api/v1/markets", headers=headers(tok), json={
        "name": "Popular Annex", "city": "Lagos", "state": "Lagos", "latitude": 6.5, "longitude": 3.4})

    res = await client.get("/api/v1/locations/suggest", params={"q": "Popular", "limit": 2}, headers=headers(tok))
    rows = res.json()
    assert len(rows) <= 2
    assert rows[0]["label"] == "Popular Market", rows
    assert rows[0]["uses"] == 3, rows


async def test_suggest_offers_areas_that_other_traders_typed(client: AsyncClient) -> None:
    """The LGA / Area box completes from real entered values rather than from a transcription of an
    official list, because published LGA lists disagree with each other on spelling and membership."""
    tok = await _owner(client)
    for name, city in (("Area Trader A", "Alimosho"), ("Area Trader B", "Alimosho"), ("Area Trader C", "Ajeromi-Ifelodun")):
        biz = await new_business(client, tok, name)
        await client.patch(f"/api/v1/businesses/{biz['id']}", headers=headers(tok), json={"city": city})
    res = await client.get("/api/v1/locations/suggest", params={"q": "Al", "kind": "area"}, headers=headers(tok))
    assert res.status_code == 200, res.text
    rows = res.json()
    assert [r["label"] for r in rows] == ["Alimosho"], rows
    assert rows[0]["kind"] == "area"
    # Most-entered first, so a trader in a busy area sees it at the top.
    broad = await client.get("/api/v1/locations/suggest", params={"q": "A"}, headers=headers(tok))
    labels = [r["label"] for r in broad.json()]
    assert labels.index("Alimosho") < labels.index("Ajeromi-Ifelodun"), labels


async def test_suggest_refuses_an_unknown_kind(client: AsyncClient) -> None:
    tok = await _owner(client)
    res = await client.get("/api/v1/locations/suggest", params={"q": "Ik", "kind": "planet"}, headers=headers(tok))
    assert res.status_code == 422, res.text


async def test_suggest_rejects_an_empty_or_absurd_term(client: AsyncClient) -> None:
    tok = await _owner(client)
    assert (await client.get("/api/v1/locations/suggest", params={"q": ""}, headers=headers(tok))).status_code == 422
    assert (await client.get("/api/v1/locations/suggest", params={"q": "x" * 80}, headers=headers(tok))).status_code == 422
