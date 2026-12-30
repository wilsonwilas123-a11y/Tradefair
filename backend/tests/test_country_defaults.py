"""Currency and timezone come from the account's country, not from the signup form."""

from app.core.country_defaults import defaults_for_country, normalise_country


def test_known_countries_map_to_their_currency() -> None:
    assert defaults_for_country("NG") == ("NGN", "Africa/Lagos")
    assert defaults_for_country("gh") == ("GHS", "Africa/Accra")
    assert defaults_for_country("KE") == ("KES", "Africa/Nairobi")


def test_missing_country_is_nigeria() -> None:
    assert normalise_country(None) == "NG"
    assert normalise_country("") == "NG"
    assert defaults_for_country(None) == ("NGN", "Africa/Lagos")
