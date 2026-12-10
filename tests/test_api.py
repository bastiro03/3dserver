"""Tests for the Nintendo 3DS Ninja e-commerce API endpoints."""

from __future__ import annotations

from typing import Any

import pytest
from django.test import Client, RequestFactory

from api import views as api_views
from shopdeckdb.models import (
    Client3DS,
    Title,
    Vote,
    item,
    ownedTicket,
    ownedTitle,
    redeemableCard,
    wishlistedTitle,
)


@pytest.mark.django_db
def test_static_and_info_endpoints(client: Client) -> None:
    resp = client.get("/ninja/ws/service_hosts")
    assert resp.status_code == 200
    assert len(resp.json()["services"]["service"]) == 3

    resp = client.get("/ninja/ws/country/US")
    assert resp.status_code == 200
    assert resp.json()["country_detail"]["iso_code"] == "US"

    assert client.get("/ninja/ws/my/wishlist/notice").json()["wishlist_notice"]["total"] == 0
    assert client.get("/ninja/ws/my/owned_coupons").json() == {"coupons": {}}
    assert client.get("/ninja/ws/my/npns_status").json() == {}
    assert client.get("/ninja/ws/titles/id_pair").status_code == 401
    assert client.get("/ninja/ws/my/votes").status_code == 400
    assert client.post("/ninja/ws/my/votes").status_code == 400
    assert client.post("/ninja/ws/my/votable_titles/!put").status_code == 400
    assert api_views.vote(RequestFactory().get("/ninja/ws/my/votes")).status_code == 405


@pytest.mark.django_db
def test_session_lifecycle_and_missing_user_agent(
    client: Client,
    client_3ds: Client3DS,
) -> None:
    # Missing / unknown device
    assert client.post("/ninja/ws/my/session/!open").json() == {"error": True}
    assert client.post("/ninja/ws/my/session/!open", {"device_id": "unknown"}).json() == {
        "error": True
    }

    # Regression: missing User-Agent header must still return a valid JSON response.
    resp = client.post("/ninja/ws/my/session/!open", {"device_id": client_3ds.consoleid})
    assert resp.status_code == 200
    assert resp.json()["session_config"]["country"] == client_3ds.country
    assert "JSESSIONID" in resp.cookies

    # MINT full session config
    mint_resp = client.post(
        "/ninja/ws/my/session/!open?_type=json",
        {"device_id": client_3ds.consoleid},
        HTTP_USER_AGENT="MINT/1.0",
    )
    assert mint_resp.status_code == 200
    assert mint_resp.json()["session_config"]["pid"] == client_3ds.id

    # Session-authenticated endpoints work
    assert client.get("/ninja/ws/my/balance/current").json()["balance"]["raw_value"] == "500"
    assert client.get("/ninja/ws/my/language").json()["session_config"]["saved_lang"] == "en"
    assert client.get("/ninja/ws/my/tax_location").json()["tax_location"]["state_code"] == "US"
    tx_resp = client.get("/ninja/ws/my/transactions")
    assert tx_resp.status_code == 200
    assert tx_resp.json()["transactions"]["total"] == 0

    # Closing session invalidates subsequent calls
    assert client.post("/ninja/ws/my/session/!close").status_code == 200
    timeout_resp = client.get("/ninja/ws/my/balance/current")
    assert timeout_resp.status_code == 400
    assert timeout_resp.json()["error"]["code"] == "3010"


@pytest.mark.django_db
def test_open_session_rejects_terminated_client(
    client: Client,
    client_3ds: Client3DS,
) -> None:
    client_3ds.is_terminated = True
    client_3ds.save()
    resp = client.post("/ninja/ws/my/session/!open", {"device_id": client_3ds.consoleid})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "8008"


@pytest.mark.django_db
def test_wishlist_endpoints_and_m2m_star_rating_regression(
    ninja_client: Client,
    sample_title: Title,
) -> None:
    assert (
        ninja_client.post("/ninja/ws/my/wishlist/!put", {"id": str(sample_title.id)}).json() == {}
    )
    # Duplicate add fails
    assert ninja_client.post("/ninja/ws/my/wishlist/!put", {"id": str(sample_title.id)}).json() == {
        "error": True
    }
    # Invalid ID fails safely
    assert ninja_client.post("/ninja/ws/my/wishlist/!put", {"id": "not-an-int"}).json() == {
        "error": True
    }

    # Regression: wishlist serialization uses entry.title.rating_score and M2M genres.
    resp = ninja_client.get("/ninja/ws/my/wishlist")
    assert resp.status_code == 200
    data = resp.json()["wishlist"]
    assert data["total"] == 1
    entry = data["wished_title"][0]
    assert entry["name"] == sample_title.name
    assert entry["display_genre"] == "Action / RPG"
    assert entry["star_rating_info"]["votes"] == 10
    assert entry["star_rating_info"]["star5"] == 6

    # Delete wishlist
    assert ninja_client.post(f"/ninja/ws/my/wishlist/{sample_title.id}/!delete").json() == {}
    assert not wishlistedTitle.objects.exists()
    # Second delete returns error
    assert ninja_client.post(f"/ninja/ws/my/wishlist/{sample_title.id}/!delete").json() == {
        "error": True
    }


@pytest.mark.django_db
def test_ownedtitles_sequential_index_and_shared_titles(
    ninja_client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
    catalog_deps: dict[str, Any],
) -> None:
    second_title = Title.objects.create(
        tid="0004000000999900",
        name="Second Quest",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/t2.png",
        icon_url="https://example.com/i2.png",
        banner_url="https://example.com/b2.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-SEC2",
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
        price=0,
    )
    ownedTitle.objects.create(
        title=sample_title,
        ticketid="0004000000000001",
        version=sample_title.version,
        owner=client_3ds,
    )
    ownedTitle.objects.create(
        title=second_title,
        ticketid="0004000000000002",
        version=second_title.version,
        owner=client_3ds,
    )

    # Regression: indices must increment (0, 1), not stay stuck at 0.
    ids_resp = ninja_client.get("/ninja/ws/my/shared_title_ids")
    assert ids_resp.status_code == 200
    owned_list = ids_resp.json()["owned_titles"]["owned_title"]
    assert [entry["index"] for entry in owned_list] == [0, 1]

    # Regression: shared_titles uses entry.title.rating_score and handles empty M2M genres.
    shared_resp = ninja_client.get("/ninja/ws/my/shared_titles")
    assert shared_resp.status_code == 200
    shared = shared_resp.json()["owned_titles"]
    assert shared["total"] == 2
    assert shared["owned_title"][0]["star_rating_info"]["votes"] == 10
    assert shared["owned_title"][1]["display_genre"] == ""


@pytest.mark.django_db
def test_online_prices_ec_info_prepurchase_and_public_status(
    ninja_client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
    catalog_deps: dict[str, Any],
) -> None:
    free_title = Title.objects.create(
        tid="0004000000777700",
        name="Free Demo",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/tf.png",
        icon_url="https://example.com/if.png",
        banner_url="https://example.com/bf.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-FREE",
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
        price=0,
        public=False,
    )
    ownedTitle.objects.create(
        title=free_title,
        ticketid="0004000000000003",
        version=free_title.version,
        owner=client_3ds,
    )

    resp = ninja_client.get(
        f"/ninja/ws/US/titles/online_prices?title[]={sample_title.id},{free_title.id}"
    )
    assert resp.status_code == 200
    prices = resp.json()["online_prices"]["online_price"]
    assert len(prices) == 2
    assert prices[0]["price"]["regular_price"]["amount"] == "100 Credit"
    assert prices[0]["title_owned"] is False
    assert prices[1]["price"]["regular_price"]["amount"] == "Free"
    assert prices[1]["title_owned"] is True

    # Invalid/missing params return error JSON instead of 500
    assert ninja_client.get("/ninja/ws/US/titles/online_prices").json() == {"error": True}
    assert ninja_client.get("/ninja/ws/US/titles/online_prices?title[]=abc").json() == {
        "error": True
    }

    ec_resp = ninja_client.get(f"/ninja/ws/US/title/{sample_title.id}/ec_info")
    assert ec_resp.json()["title_ec_info"]["title_id"] == sample_title.tid

    pre_resp = ninja_client.get(f"/ninja/ws/US/title/{sample_title.id}/prepurchase_info")
    assert pre_resp.json()["prepurchase_info"]["post_balance"]["raw_value"] == "400"

    pub_resp = ninja_client.get(f"/ninja/ws/US/title/public_status?ns_uid={sample_title.id}")
    assert pub_resp.json()["title_public_status"]["public_status"] == "PUBLIC"
    priv_resp = ninja_client.get(f"/ninja/ws/US/title/public_status?ns_uid={free_title.id}")
    assert priv_resp.json()["title_public_status"]["public_status"] == "PRIVATE"
    assert ninja_client.get("/ninja/ws/US/title/public_status?ns_uid=bad").status_code == 400


@pytest.mark.django_db
def test_purchase_title_and_redownload_already_owned(
    ninja_client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    resp = ninja_client.post(f"/ninja/ws/US/title/{sample_title.id}/!purchase")
    assert resp.status_code == 200
    first_ticket = resp.json()["transaction_result"]["ticket_id"]
    client_3ds.refresh_from_db()
    assert client_3ds.balance == 400

    # Regression: re-downloading an already-owned title works even with 0 balance.
    client_3ds.balance = 0
    client_3ds.save()
    redownload = ninja_client.post(f"/ninja/ws/US/title/{sample_title.id}/!purchase")
    assert redownload.status_code == 200
    assert redownload.json()["transaction_result"]["ticket_id"] == first_ticket

    # Insufficient funds on unowned title returns 400 error 8167.
    ownedTitle.objects.all().delete()
    broke_resp = ninja_client.post(f"/ninja/ws/US/title/{sample_title.id}/!purchase")
    assert broke_resp.status_code == 400
    assert broke_resp.json()["error"]["code"] == "8167"

    # Non-public title rejected with 400 error 6265.
    sample_title.public = False
    sample_title.save()
    priv_resp = ninja_client.post(f"/ninja/ws/US/title/{sample_title.id}/!purchase")
    assert priv_resp.status_code == 400
    assert priv_resp.json()["error"]["code"] == "6265"


@pytest.mark.django_db
def test_purchase_ticket(
    ninja_client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
    sample_item: item,
) -> None:
    resp = ninja_client.post(
        f"/ninja/ws/US/title/{sample_title.id}/tickets/!purchase_ctr",
        {"item_id[]": str(sample_item.id)},
    )
    assert resp.status_code == 200
    assert ownedTicket.objects.filter(item=sample_item, owner=client_3ds).exists()
    client_3ds.refresh_from_db()
    assert client_3ds.balance == 450

    # Wrong title ID mismatch fails safely
    bad_tid = ninja_client.post(
        f"/ninja/ws/US/title/{sample_title.id + 999}/tickets/!purchase_ctr",
        {"item_id[]": str(sample_item.id)},
    )
    assert bad_tid.json() == {"error": True}


@pytest.mark.django_db
def test_redeemable_cards_prepaid_and_title_redemption(
    ninja_client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    money_card = redeemableCard.objects.create(
        code="MONEY12345678901", is_money=True, content="250"
    )
    title_card = redeemableCard.objects.create(
        code="TITLE12345678901",
        is_money=False,
        content=sample_title.tid,
    )

    # Check cards
    assert (
        ninja_client.post(
            "/ninja/ws/redeemable_card/!check",
            {"card_number": money_card.code},
        ).json()["redeemable_card"]["cash"]["raw_value"]
        == "250"
    )
    assert (
        ninja_client.post(
            "/ninja/ws/redeemable_card/!check",
            {"card_number": title_card.code},
        ).json()["redeemable_card"]["title_ec_info"]["title_id"]
        == sample_title.tid
    )
    assert (
        ninja_client.post(
            "/ninja/ws/redeemable_card/!check",
            {"card_number": title_card.code, "tin": "1"},
        ).status_code
        == 400
    )

    # Prereplenish preview + validation regression
    pre = ninja_client.get("/ninja/ws/my/balance/prereplenish_info?replenish_amount=250")
    assert pre.status_code == 200
    assert pre.json()["prereplenish_info"]["post_balance"]["raw_value"] == "750"
    assert ninja_client.get("/ninja/ws/my/balance/prereplenish_info").status_code == 400
    assert (
        ninja_client.get("/ninja/ws/my/balance/prereplenish_info?replenish_amount=nan").status_code
        == 400
    )

    # Regression: redeeming a title card on add_prepaid must be rejected (400).
    wrong_type = ninja_client.post(
        "/ninja/ws/my/balance/current/!add_prepaid",
        {"card_number": title_card.code},
    )
    assert wrong_type.status_code == 400
    assert wrong_type.json()["error"]["code"] == "6969"

    # Redeem money card once; second attempt rejected.
    add_resp = ninja_client.post(
        "/ninja/ws/my/balance/current/!add_prepaid",
        {"card_number": money_card.code},
    )
    assert add_resp.status_code == 200
    client_3ds.refresh_from_db()
    assert client_3ds.balance == 750
    dup_money = ninja_client.post(
        "/ninja/ws/my/balance/current/!add_prepaid",
        {"card_number": money_card.code},
    )
    assert dup_money.status_code == 400
    assert dup_money.json()["error"]["code"] == "4626"

    # Redeem title card once; second attempt MUST be rejected (regression!).
    redeem_resp = ninja_client.post(
        f"/ninja/ws/US/title/{sample_title.id}/!redeem",
        {"card_number": title_card.code},
    )
    assert redeem_resp.status_code == 200
    assert ownedTitle.objects.filter(title=sample_title, owner=client_3ds).exists()

    dup_title = ninja_client.post(
        f"/ninja/ws/US/title/{sample_title.id}/!redeem",
        {"card_number": title_card.code},
    )
    assert dup_title.status_code == 400
    assert dup_title.json()["error"]["code"] == "3101"

    # Raw balance endpoint
    assert (
        ninja_client.post(
            "/ninja/ws/my/balance/current_raw",
            {"device_id": client_3ds.consoleid},
        ).content
        == b"750"
    )
    assert ninja_client.post("/ninja/ws/my/balance/current_raw", {"device_id": "nope"}).content == (
        b"0"
    )


@pytest.mark.django_db
def test_transactions_votable_titles_and_votes_endpoints(
    ninja_client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    ownedTitle.objects.create(
        title=sample_title,
        ticketid="0004000000000099",
        version=sample_title.version,
        owner=client_3ds,
    )

    tx_resp = ninja_client.get("/ninja/ws/my/transactions")
    assert tx_resp.status_code == 200
    tx_data = tx_resp.json()["transactions"]
    assert tx_data["total"] == 1
    assert tx_data["transaction"][0]["description"] == sample_title.name
    assert tx_data["transaction"][0]["id"] == sample_title.id
    assert tx_data["transaction"][0]["index"] == 1

    votable_resp = ninja_client.post("/ninja/ws/my/votable_titles/!put")
    assert votable_resp.status_code == 200
    votable_data = votable_resp.json()["contents"]
    assert votable_data["total"] == 1
    assert votable_data["content"][0]["title"]["id"] == sample_title.id
    assert votable_data["content"][0]["title"]["eshop_sales"] is True

    # Missing parameter rejected with 400
    missing_resp = ninja_client.post("/ninja/ws/my/votes", {"id": str(sample_title.id)})
    assert missing_resp.status_code == 400

    # Invalid numeric / out-of-range parameters rejected with 400
    bad_num = ninja_client.post(
        "/ninja/ws/my/votes",
        {
            "id": "nope",
            "age": "20",
            "gender": "M",
            "q3": "5",
            "q4": "true",
            "q5": "false",
        },
    )
    assert bad_num.status_code == 400

    out_of_range = ninja_client.post(
        "/ninja/ws/my/votes",
        {
            "id": str(sample_title.id),
            "age": "20",
            "gender": "M",
            "q3": "9",
            "q4": "true",
            "q5": "false",
        },
    )
    assert out_of_range.status_code == 400

    # Non-existent title returns 404
    not_found = ninja_client.post(
        "/ninja/ws/my/votes",
        {
            "id": "999999",
            "age": "20",
            "gender": "M",
            "q3": "5",
            "q4": "true",
            "q5": "false",
        },
    )
    assert not_found.status_code == 404

    # Valid vote succeeds and is listed by GET /ninja/ws/my/votes
    ok_vote = ninja_client.post(
        "/ninja/ws/my/votes",
        {
            "id": str(sample_title.id),
            "age": "25",
            "gender": "M",
            "q3": "5",
            "q4": "true",
            "q5": "false",
        },
    )
    assert ok_vote.status_code == 200
    assert ok_vote.json() == {}
    assert Vote.objects.filter(client=client_3ds, voted_title=sample_title, q3="5").exists()

    list_votes = ninja_client.get("/ninja/ws/my/votes")
    assert list_votes.status_code == 200
    votes_data = list_votes.json()["votes"]
    assert votes_data["total"] == 1
    assert votes_data["vote"][0]["id"] == sample_title.id
    assert votes_data["vote"][0]["q4"] is True
    assert votes_data["vote"][0]["q5"] is False
