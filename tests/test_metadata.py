"""Tests for the Nintendo 3DS Samurai metadata API endpoints."""

from __future__ import annotations

import datetime
from typing import Any

import pytest
from django.test import Client

from shopdeckdb.models import (
    Client3DS,
    Title,
    Vote,
    announcement,
    motd,
    movie,
    searchCategory,
)


@pytest.mark.django_db
def test_basic_metadata_endpoints(
    client: Client,
    catalog_deps: dict[str, Any],
) -> None:
    announcement.objects.create(title="Plain News", content="Hello\\nWorld", is_banner=False)
    announcement.objects.create(
        title="Banner News",
        content="Big event",
        is_banner=True,
        banner_url="https://example.com/news.png",
    )
    motd.objects.create(content="Second", order=2)
    motd.objects.create(content="First", order=1)
    searchCategory.objects.create(name="3DS Games", platform_list=str(catalog_deps["platform"].id))

    news_data = client.get("/samurai/ws/US/news").json()["news"]
    assert news_data["length"] == 2
    banner_entry = next(e for e in news_data["news_entry"] if e["headline"] == "Banner News")
    assert banner_entry["description"].startswith("(banner:1)")
    assert banner_entry["images"]["image"][0]["url"] == "https://example.com/news.png"

    telops = client.get("/samurai/ws/US/telops").json()["telops"]
    assert telops["telop"] == ["First", "Second"]

    assert client.get("/samurai/ws/US/languages").json() == {"error": True}
    assert (
        client.get("/samurai/ws/US/languages?lang=en").json()["languages"]["language"][0][
            "iso_code"
        ]
        == "en"
    )

    assert "body" in client.get("/samurai/ws/US/eshop_message/about").json()["text"]
    assert "body" in client.get("/samurai/ws/US/eshop_message/agreement_send_info").json()["text"]

    assert client.get("/samurai/ws/US/directories").json()["directories"]["length"] == 1
    assert (
        len(
            client.get("/samurai/ws/US/searchcategory").json()["search_categories"][
                "search_category_group"
            ][0]["search_category"]
        )
        == 1
    )
    assert len(client.get("/samurai/ws/US/genres").json()["genres"]["genre"]) == 2
    assert len(client.get("/samurai/ws/US/publishers").json()["publishers"]["publisher"]) == 1
    assert client.get("/samurai/ws/US/rankings").json()["length"] == 1
    ranking_resp = client.get("/samurai/ws/US/ranking/1")
    assert ranking_resp.status_code == 200
    assert ranking_resp.json()["ranking"]["id"] == 1


@pytest.mark.django_db
def test_directory_pagination_and_price_range_filter_regression(
    client: Client,
    sample_title: Title,
    sample_movie: movie,
    catalog_deps: dict[str, Any],
) -> None:
    cheap = Title.objects.create(
        tid="0004000000111100",
        name="Budget Game",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/t.png",
        icon_url="https://example.com/i.png",
        banner_url="https://example.com/b.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-BUDG",
        category=catalog_deps["category"],
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
        price=20,
    )
    cheap.genre.add(catalog_deps["genre_action"])

    cid = catalog_deps["category"].id
    # Unfiltered includes titles + movies and works without offset param.
    resp = client.get(f"/samurai/ws/US/directory/{cid}")
    assert resp.status_code == 200
    contents = resp.json()["directory"]["contents"]
    assert contents["total"] == 3
    assert contents["length"] == 3

    # Regression: combined price_min + price_max filter (previously crashed with UnboundLocalError).
    filtered = client.get(f"/samurai/ws/US/directory/{cid}?offset=0&price_min=50&price_max=150")
    assert filtered.status_code == 200
    f_contents = filtered.json()["directory"]["contents"]
    assert f_contents["total"] == 1
    assert f_contents["content"][0]["title"]["id"] == sample_title.id

    # Regression: M2M genre filter with multiple genres must not duplicate rows.
    g_ids = f"{catalog_deps['genre_action'].id},{catalog_deps['genre_rpg'].id}"
    dedup = client.get(f"/samurai/ws/US/directory/{cid}?genre[]={g_ids}&offset=0")
    assert dedup.json()["directory"]["contents"]["total"] == 2

    # Regression: offset + limit pagination works cleanly.
    page2 = client.get(f"/samurai/ws/US/directory/{cid}?offset=1&limit=1")
    assert page2.json()["directory"]["contents"]["offset"] == 1
    assert page2.json()["directory"]["contents"]["total"] == 3

    # Invalid numeric query param returns 400.
    assert client.get(f"/samurai/ws/US/directory/{cid}?price_min=nope").status_code == 400
    assert client.get("/samurai/ws/US/directory/99999").json() == {"error": True}


@pytest.mark.django_db
def test_title_detail_m2m_and_nullable_screenshot_regression(
    client: Client,
    sample_title: Title,
    catalog_deps: dict[str, Any],
) -> None:
    demo = Title.objects.create(
        tid="0004000200123400",
        name="Sample Demo",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/dt.png",
        icon_url="https://example.com/di.png",
        banner_url="https://example.com/db.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-DEMO",
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
    )
    sample_title.demo = demo
    sample_title.save()

    resp = client.get(f"/samurai/ws/US/title/{sample_title.id}")
    assert resp.status_code == 200
    data = resp.json()["title"]
    assert data["display_genre"] == "Action / RPG"
    assert data["keywords"]["keyword"] == ["adventure"]
    assert data["rating_info"]["descriptor"]["descriptor"] == [{"name": "Cartoon Violence"}]
    assert data["demo_available"] is True
    assert data["demo_titles"]["demo_title"][0]["id"] == demo.id
    assert len(data["screenshots"]["screenshot"]) == 2

    # Regression: desc=None and uneven/None screenshots must not crash.
    sample_title.desc = None
    sample_title.screenshot_upper_url = "https://example.com/u1.png \\ https://example.com/u2.png"
    sample_title.screenshot_lower_url = "https://example.com/l1.png"
    sample_title.save()
    uneven_resp = client.get(f"/samurai/ws/US/title/{sample_title.id}")
    assert uneven_resp.status_code == 200
    assert len(uneven_resp.json()["title"]["screenshots"]["screenshot"]) == 1

    # Missing title returns 5668 error.
    assert client.get("/samurai/ws/US/title/99999").json()["error"]["code"] == "5668"


@pytest.mark.django_db
def test_contents_and_titles_freeword_regression(
    client: Client,
    sample_title: Title,
    sample_movie: movie,
    catalog_deps: dict[str, Any],
) -> None:
    Title.objects.create(
        tid="0004000000222200",
        name="Unrelated Puzzle",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/tp.png",
        icon_url="https://example.com/ip.png",
        banner_url="https://example.com/bp.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-PUZZ",
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
    )

    # Regression: contents works even when freeword or offset is omitted (includes movies).
    all_contents = client.get("/samurai/ws/US/contents")
    assert all_contents.status_code == 200
    assert all_contents.json()["contents"]["total"] == 3

    # Regression: titles freeword must filter and NOT be overwritten by title[]==None branch!
    fw_resp = client.get("/samurai/ws/US/titles?freeword=Super%20Sample&offset=0")
    assert fw_resp.status_code == 200
    fw_contents = fw_resp.json()["contents"]
    assert fw_contents["total"] == 1
    assert fw_contents["content"][0]["title"]["id"] == sample_title.id

    # Lookup by explicit title[] list
    by_id = client.get(f"/samurai/ws/US/titles?title[]={sample_title.id}")
    assert by_id.status_code == 200
    assert by_id.json()["contents"]["total"] == 1

    # Movies endpoints + 7-day release_date_after filter
    assert client.get(f"/samurai/ws/US/movie/{sample_movie.id}").json()["movie"]["id"] == (
        sample_movie.id
    )
    assert client.get("/samurai/ws/US/movie/99999").json() == {"error": True}

    old_movie = movie.objects.create(
        name="Ancient Trailer",
        thumbnail_url="https://example.com/ot.png",
        banner_url="https://example.com/ob.png",
        is_3d=False,
        moflex_url="https://example.com/old.moflex",
        time_in_sec=30,
    )
    movie.objects.filter(pk=old_movie.pk).update(
        date=datetime.date.today() - datetime.timedelta(days=30)
    )
    recent_movies = client.get("/samurai/ws/US/movies?offset=0&release_date_after=1")
    assert recent_movies.status_code == 200
    assert recent_movies.json()["contents"]["total"] == 1
    assert recent_movies.json()["contents"]["content"][0]["movie"]["id"] == sample_movie.id


@pytest.mark.django_db
def test_ranking_orders_public_titles_by_vote_score_and_handles_m2m_genres(
    client: Client,
    client_3ds: Client3DS,
    sample_title: Title,
    catalog_deps: dict[str, Any],
) -> None:
    lower_rated = Title.objects.create(
        tid="0004000000333300",
        name="Lower Rated Game",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/lt.png",
        icon_url="https://example.com/li.png",
        banner_url="https://example.com/lb.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-LOWR",
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
    )
    lower_rated.genre.add(catalog_deps["genre_action"])

    hidden_title = Title.objects.create(
        tid="0004000000444400",
        name="Hidden Draft",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        thumbnail_url="https://example.com/ht.png",
        icon_url="https://example.com/hi.png",
        banner_url="https://example.com/hb.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-HIDN",
        webSite=catalog_deps["webSite"],
        platform=catalog_deps["platform"],
        public=False,
    )

    Vote.objects.create(
        client=client_3ds,
        voted_title=sample_title,
        age=24,
        gender="M",
        q3="5",
        q4=True,
        q5=False,
    )
    Vote.objects.create(
        client=client_3ds,
        voted_title=sample_title,
        age=29,
        gender="F",
        q3="4",
        q4=False,
        q5=True,
    )
    Vote.objects.create(
        client=client_3ds,
        voted_title=lower_rated,
        age=18,
        gender="M",
        q3="2",
        q4=False,
        q5=False,
    )
    Vote.objects.create(
        client=client_3ds,
        voted_title=hidden_title,
        age=20,
        gender="M",
        q3="5",
        q4=True,
        q5=True,
    )

    resp = client.get("/samurai/ws/US/ranking/1")
    assert resp.status_code == 200
    ranking_contents = resp.json()["ranking"]["contents"]
    assert ranking_contents["total"] == 2
    assert ranking_contents["length"] == 2

    first = ranking_contents["content"][0]["title"]
    second = ranking_contents["content"][1]["title"]
    assert first["id"] == sample_title.id
    assert first["display_genre"] == "Action / RPG"
    assert first["star_rating_info"]["score"] == "4.50"
    assert first["star_rating_info"]["votes"] == 2
    assert first["star_rating_info"]["star5"] == 1
    assert first["star_rating_info"]["star4"] == 1
    assert second["id"] == lower_rated.id
    assert second["star_rating_info"]["score"] == "2.00"
    assert second["star_rating_info"]["votes"] == 1
    assert second["star_rating_info"]["star2"] == 1
