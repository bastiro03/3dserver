"""Tests for ShopMiddleware and WebUI views (including XSS and open-redirect fixes)."""

from __future__ import annotations

import pytest
from django.test import Client, override_settings

from shopdeckdb.models import (
    Client3DS,
    Title,
    User,
    ownedTitle,
    redeemableCard,
    wishlistedTitle,
)


@pytest.mark.django_db
def test_middleware_maintenance_mode(client: Client) -> None:
    with override_settings(IN_MAINTENANCE=True, MAINTENANCE_MSG="Scheduled upkeep."):
        api_resp = client.get("/ninja/ws/service_hosts")
        assert api_resp.status_code == 400
        assert api_resp.json()["error"]["code"] == "6516"
        assert api_resp.json()["error"]["message"] == "Scheduled upkeep."

        samurai_resp = client.get("/samurai/ws/US/news")
        assert samurai_resp.status_code == 400
        assert samurai_resp.json()["error"]["message"] == "Scheduled upkeep."

        web_resp = client.get("/")
        assert web_resp.status_code == 503


@pytest.mark.django_db
def test_middleware_auth_and_account_status(
    client: Client,
    webui_user: User,
    client_3ds: Client3DS,
) -> None:
    # Unauthenticated access to protected WebUI route redirects to "/"
    assert client.get("/wishlist").status_code == 302
    assert client.get("/wishlist")["Location"] == "/"

    # Unauthenticated access to /admin/ is allowed (redirects to admin login, not "/")
    admin_resp = client.get("/admin/")
    assert admin_resp.status_code == 302
    assert "/admin/login/" in admin_resp["Location"]

    # Misconfigured user (linked_ds=None) receives 403 on WebUI, but can still log out
    orphan = User.objects.create_user("orphan", "o@example.com", "ValidPassword123!")
    client.force_login(orphan)
    assert client.get("/wishlist").status_code == 403
    assert client.get("/logout").status_code == 302

    # Terminated 3DS receives 403 on WebUI
    client_3ds.is_terminated = True
    client_3ds.save()
    client.force_login(webui_user)
    assert client.get("/wishlist").status_code == 403


@pytest.mark.django_db
def test_webui_login_register_and_logout(
    client: Client,
    client_3ds: Client3DS,
) -> None:
    # Register validation paths (including missing POST fields)
    assert b"All fields" in client.post("/signup", {}).content
    assert (
        b"Passwords don&#x27;t match"
        in client.post(
            "/signup",
            {
                "username": "u1",
                "password": "abc",
                "passwordconfirm": "xyz",
                "email": "u1@example.com",
                "3dskey": client_3ds.uniquekey,
            },
        ).content
    )
    assert (
        b"Email is not valid"
        in client.post(
            "/signup",
            {
                "username": "u1",
                "password": "abc",
                "passwordconfirm": "abc",
                "email": "not-an-email",
                "3dskey": client_3ds.uniquekey,
            },
        ).content
    )
    assert (
        b"not found"
        in client.post(
            "/signup",
            {
                "username": "u1",
                "password": "abc",
                "passwordconfirm": "abc",
                "email": "u1@example.com",
                "3dskey": "BADKEY",
            },
        ).content
    )

    # Successful signup
    ok_signup = client.post(
        "/signup",
        {
            "username": "newplayer",
            "password": "StrongPassword123!",
            "passwordconfirm": "StrongPassword123!",
            "email": "newplayer@example.com",
            "3dskey": client_3ds.uniquekey,
        },
    )
    assert ok_signup.status_code == 302
    assert ok_signup["Location"] == "/login"

    # Second signup with same 3DS key is rejected
    dup_ds = client.post(
        "/signup",
        {
            "username": "otherplayer",
            "password": "StrongPassword123!",
            "passwordconfirm": "StrongPassword123!",
            "email": "other@example.com",
            "3dskey": client_3ds.uniquekey,
        },
    )
    assert b"already linked" in dup_ds.content

    # Login edge cases & success
    assert b"All fields" in client.post("/login", {}).content
    assert (
        b"incorrect"
        in client.post(
            "/login",
            {"username": "newplayer", "password": "wrong"},
        ).content
    )
    login_resp = client.post(
        "/login",
        {"username": "newplayer", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 302
    assert client.get("/logout").status_code == 302


@pytest.mark.django_db
def test_webui_catalog_title_xss_and_wishlist_open_redirect_protection(
    client: Client,
    webui_user: User,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    # Guest sees welcome page
    assert client.get("/").status_code == 200

    client.force_login(webui_user)

    # Outdated owned title triggers update badge count = 1
    ownedTitle.objects.create(
        title=sample_title,
        ticketid="0004000000000011",
        version=1024,
        owner=client_3ds,
    )
    home = client.get("/")
    assert home.status_code == 200
    assert home.context["updates"] == 1

    # All titles sorting + updates context present
    for sort in ("", "name_asc", "name_desc", "date_asc", "date_desc"):
        resp = client.get(f"/titles/?sort={sort}")
        assert resp.status_code == 200
        assert resp.context["updates"] == 1

    # Security regression: XSS in title description must be HTML-escaped.
    sample_title.desc = "<script>alert('xss')</script>\nSecond line"
    sample_title.screenshot_merged_url = None
    sample_title.save()
    title_resp = client.get(f"/title/{sample_title.id}")
    assert title_resp.status_code == 200
    assert b"<script>alert('xss')</script>" not in title_resp.content
    assert (
        b"&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;<br>Second line" in title_resp.content
    )
    assert b"Action, RPG" in title_resp.content

    # Wishlist add/remove + open redirect security regression
    assert client.get("/wishlist/add?id=bad").status_code == 400
    add_resp = client.get(f"/wishlist/add?id={sample_title.id}")
    assert add_resp.status_code == 302
    assert wishlistedTitle.objects.filter(title=sample_title, owner=client_3ds).exists()
    assert client.get("/wishlist").status_code == 200

    evil_redirect = client.get(
        f"/wishlist/remove?id={sample_title.id}&redirect=https://evil.example/phish"
    )
    assert evil_redirect.status_code == 302
    assert evil_redirect["Location"] == "/wishlist"
    assert not wishlistedTitle.objects.exists()

    # Removing a title that is not wishlisted shows accurate error message
    not_wishlisted = client.get(f"/wishlist/remove?id={sample_title.id}&redirect=/wishlist")
    assert not_wishlisted.status_code == 400
    assert b"not in your wishlist" in not_wishlisted.content


@pytest.mark.django_db
def test_webui_balance_downloaded_search_and_random(
    client: Client,
    webui_user: User,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    client.force_login(webui_user)

    assert client.get("/ecommerce/current").status_code == 200
    assert b"No code was found" in client.get("/ecommerce/add").content

    card = redeemableCard.objects.create(code="WEBCARD123456789", is_money=True, content="150")
    preview = client.get(f"/ecommerce/add?card={card.code}")
    assert preview.status_code == 200
    assert b"150 Credit" in preview.content

    redeem = client.get(f"/ecommerce/add?card={card.code}&go=1")
    assert redeem.status_code == 200
    client_3ds.refresh_from_db()
    assert client_3ds.balance == 650

    # Re-using card fails
    assert b"already been used" in client.get(f"/ecommerce/add?card={card.code}&go=1").content

    # Downloaded & search views
    assert client.get("/downloaded").status_code == 200
    assert client.get("/search").status_code == 200
    assert b"only one search field" in client.get("/search?title_name=Super&tid=0004").content
    assert sample_title.name.encode() in client.get("/search?title_name=Super").content
    assert sample_title.name.encode() in client.get(f"/search?tid={sample_title.tid}").content
    assert (
        sample_title.name.encode()
        in client.get(f"/search?product_code={sample_title.product_code}").content
    )
    assert client.post("/search").status_code == 405

    # Random title redirects to a valid title
    rand_resp = client.get("/random_title/")
    assert rand_resp.status_code == 302
    assert rand_resp["Location"] == f"/title/{sample_title.id}"

    # Custom 404 returns HTTP 404
    assert client.get("/title/999999").status_code == 404
