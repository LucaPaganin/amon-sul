import httpx

from amon_sul.sources.travelpayouts import LIMIT, TravelpayoutsSource, parse_response
from tests.conftest import fixture


def source(handler):
    return TravelpayoutsSource(
        token="SECRET", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_real_response_with_data():
    rows = parse_response(fixture("travelpayouts_MIL_SEL_2027-03.json"), "MIL", "SEL")
    assert [r["price_eur"] for r in rows] == [329, 348, 352, 408]
    assert rows[0]["airline"] == "MU" and rows[0]["transfers"] == 1
    assert rows[0]["departure_date"] == "2027-03-16"
    assert rows[0]["return_date"] == "" and rows[0]["found_at"] == ""


def test_real_empty_response():
    assert parse_response(fixture("travelpayouts_MXP_ICN_2027-09_empty.json"), "MXP", "ICN") == []


def test_token_in_header_not_in_url():
    seen = {}

    def handler(req):
        seen["url"], seen["hdr"] = str(req.url), req.headers.get("X-Access-Token")
        return httpx.Response(200, json=fixture("travelpayouts_MIL_SEL_2027-03.json"))

    rows = source(handler).month("MIL", "SEL", "2027-03", 14)
    assert len(rows) == 4 and seen["hdr"] == "SECRET" and "SECRET" not in seen["url"]


def test_http_error_has_status_and_no_secret():
    rows = source(lambda req: httpx.Response(401, json={})).month("MXP", "ICN", "2027-09", 14)
    assert rows[0]["status"] == "error" and rows[0]["error"] == "HTTP 401"
    assert "SECRET" not in rows[0]["error"] and "http" not in rows[0]["error"].lower()[5:]


def test_truncation_warning(caplog):
    one = fixture("travelpayouts_MIL_SEL_2027-03.json")["data"][0]
    payload = {"success": True, "data": [one] * LIMIT}
    with caplog.at_level("WARNING", logger="amon_sul"):
        source(lambda req: httpx.Response(200, json=payload)).month("MXP", "ICN", "2027-09", 14)
    assert "possibile troncamento" in caplog.text
