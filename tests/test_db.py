import json
from datetime import date

import httpx
import pytest

from secret_santa.db import DbError, SupabaseDb


def make_db(handler):
    client = httpx.Client(
        base_url="https://x.supabase.co/rest/v1",
        headers={"apikey": "SECRET-KEY", "Authorization": "Bearer SECRET-KEY"},
        transport=httpx.MockTransport(handler),
    )
    return SupabaseDb("https://x.supabase.co", "SECRET-KEY", client=client)


def test_due_groups_query_and_parsing():
    seen = {}

    def handler(request):
        seen["url"] = request.url
        return httpx.Response(200, json=[{"id": "g1", "name": "Office", "gift_date": "2026-12-23"}])

    groups = make_db(handler).due_groups(date(2026, 12, 15))

    assert seen["url"].params["status"] == "eq.open"
    assert seen["url"].params["signup_deadline"] == "lt.2026-12-15"
    assert groups[0].name == "Office" and groups[0].gift_date == date(2026, 12, 23)


def test_participants_only_asks_for_confirmed_ones():
    seen = {}

    def handler(request):
        seen["url"] = request.url
        return httpx.Response(200, json=[{"id": "p1", "username": "Ann", "email": "a@x.io"}])

    people = make_db(handler).participants("g1")

    assert seen["url"].params["group_id"] == "eq.g1"
    assert seen["url"].params["confirmed_at"] == "not.is.null"
    assert people[0].username == "Ann"


def test_draw_group_sends_pairs_as_rpc_payload():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(204)

    make_db(handler).draw_group("g1", [("a", "b"), ("b", "c"), ("c", "a")])

    assert seen["path"].endswith("/rpc/draw_group")
    assert seen["body"]["p_group_id"] == "g1"
    assert seen["body"]["p_pairs"][0] == {"giver": "a", "receiver": "b"}


def test_pending_notifications_parsing():
    row = {
        "kind": "assignment",
        "ref_id": "r1",
        "to_email": "a@example.com",
        "to_name": "Ann",
        "group_name": "Office",
        "gift_date": "2026-12-23",
        "receiver_name": "Bob",
    }
    confirm_row = row | {"kind": "confirm", "receiver_name": None, "confirm_token": "tok"}
    notifications = make_db(
        lambda r: httpx.Response(200, json=[row | {"confirm_token": None}, confirm_row])
    ).pending_notifications()
    assert notifications[0].receiver_name == "Bob"
    assert notifications[0].gift_date == date(2026, 12, 23)
    assert notifications[0].confirm_token is None
    assert notifications[1].kind == "confirm"
    assert notifications[1].confirm_token == "tok"
    assert notifications[0].budget is None


def test_pending_notifications_budget_is_parsed():
    row = {
        "kind": "assignment",
        "ref_id": "r1",
        "to_email": "a@example.com",
        "to_name": "Ann",
        "group_name": "Office",
        "gift_date": "2026-12-23",
        "receiver_name": "Bob",
        "budget": "20 EUR",
    }
    (notification,) = make_db(lambda r: httpx.Response(200, json=[row])).pending_notifications()
    assert notification.budget == "20 EUR"


def test_pending_notifications_language_is_parsed_and_defaults_to_serbian():
    row = {
        "kind": "cancelled",
        "ref_id": "r1",
        "to_email": "a@example.com",
        "to_name": "Ann",
        "group_name": "Office",
        "gift_date": "2026-12-23",
        "receiver_name": None,
    }
    english, serbian, missing, null = make_db(
        lambda r: httpx.Response(
            200,
            json=[
                row | {"language": "en"},
                row | {"language": "sr"},
                row,
                row | {"language": None},
            ],
        )
    ).pending_notifications()
    assert english.language == "en"
    assert serbian.language == "sr"
    assert missing.language == "sr"  # a database that predates the column
    assert null.language == "sr"


def test_errors_include_status_but_never_the_key():
    def handler(request):
        return httpx.Response(401, json={"message": "Invalid API key"})

    with pytest.raises(DbError) as err:
        make_db(handler).cancel_group("g1")

    assert "401" in str(err.value)
    assert "Invalid API key" in str(err.value)
    assert "SECRET-KEY" not in str(err.value)


def test_non_json_error_body_is_handled():
    with pytest.raises(DbError, match="502"):
        make_db(lambda r: httpx.Response(502, text="<html>bad gateway</html>")).participants("g1")
