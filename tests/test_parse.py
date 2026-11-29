from datetime import date

from amon_sul.config import SearchSpec
from amon_sul.sources.apify import build_run_input, parse_items
from tests.conftest import fixture


def spec(origin="MXP", cabin="economy", adults=2):
    return SearchSpec(
        "panel", "P1", origin, "ICN", date(2027, 9, 3), date(2027, 9, 17), cabin, adults
    )


def test_parse_mxp_eco(cfg):
    p = parse_items(fixture("mxp_p1_eco_1pax.json"), spec(adults=1), cfg)
    assert p.status == "ok" and len(p.itineraries) == 10
    assert p.price_low == 664 and p.flights_available == 94
    ke = next(i for i in p.itineraries if i.airline_code == "KE")
    assert ke.flight_numbers == "KE928" and ke.stops == 0 and ke.passes_filters
    assert ke.price_total_eur == ke.price_per_pax_eur == 883
    assert len(p.price_history) == 41  # solo nelle ricerche a 1 adulto


def test_pax_changes_total_not_per_pax(cfg):
    """M0: a questo DTD il prezzo per persona non cambia con i passeggeri (H3: nessun segnale)."""
    one = parse_items(fixture("mxp_p1_eco_1pax.json"), spec(adults=1), cfg)
    two = parse_items(fixture("mxp_p1_eco_2pax.json"), spec(adults=2), cfg)
    assert two.price_low == 2 * one.price_low
    a = {i.itinerary_id: i for i in one.itineraries}
    for i in two.itineraries:
        if i.itinerary_id in a:
            assert abs(i.price_per_pax_eur - a[i.itinerary_id].price_per_pax_eur) <= 1
    assert two.price_history == []


def test_goa_layover_filter(cfg):
    p = parse_items(fixture("goa_p1_eco_2pax.json"), spec("GOA"), cfg)
    assert p.itineraries
    for i in p.itineraries:
        assert i.passes_filters == (i.stops == 0 or i.min_layover_min >= 180)
    assert any(not i.passes_filters for i in p.itineraries)  # es. LH via MUC 45 min
    assert any(i.passes_filters for i in p.itineraries)


def test_premium_economy(cfg):
    p = parse_items(fixture("mxp_p1_pe_2pax.json"), spec(cabin="premium_economy"), cfg)
    assert p.status == "ok" and p.price_low == 2736


def test_empty_and_bad_currency(cfg):
    items = [{"recordType": "search", "currency": "EUR"}]
    assert parse_items(items, spec(), cfg).status == "empty"
    assert parse_items([{"recordType": "search", "currency": "USD"}], spec(), cfg).status == "error"
    assert parse_items([], spec(), cfg).status == "error"


def test_run_input(cfg):
    i = build_run_input(spec(adults=2), cfg)
    assert i["adults"] == 2 and i["returnDate"] == "2027-09-17" and i["currency"] == "EUR"
