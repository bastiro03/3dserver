"""Tests for shopdeckdb model string representations and relationships."""

from __future__ import annotations

from typing import Any

import pytest

from shopdeckdb.models import (
    Client3DS,
    Title,
    Vote,
    announcement,
    customTitleID,
    item,
    motd,
    movie,
    ownedTicket,
    ownedTitle,
    redeemableCard,
    searchCategory,
    titleMovie,
    wishlistedTitle,
)


@pytest.mark.django_db
def test_model_string_representations(
    client_3ds: Client3DS,
    catalog_deps: dict[str, Any],
    sample_title: Title,
    sample_item: item,
    sample_movie: movie,
) -> None:
    ctid = customTitleID.objects.create(tid="0004000000123400", related_to=client_3ds)
    t_movie = titleMovie.objects.create(
        name="Trailer 1",
        icon_url="https://example.com/i.png",
        banner_url="https://example.com/b.png",
        movie_url_lq="https://example.com/lq.moflex",
        time_in_sec=45,
    )
    owned_t = ownedTitle.objects.create(
        title=sample_title,
        ticketid="0004000000000001",
        version=1024,
        owner=client_3ds,
    )
    owned_tik = ownedTicket.objects.create(
        item=sample_item,
        ticketid="0004000000000002",
        owner=client_3ds,
    )
    wished = wishlistedTitle.objects.create(title=sample_title, owner=client_3ds)
    ann = announcement.objects.create(title="Notice", content="Hello")
    m = motd.objects.create(content="Welcome")
    card = redeemableCard.objects.create(code="CODE000000000001", content="100")
    sc = searchCategory.objects.create(name="All", platform_list="1")
    vote_entry = Vote.objects.create(
        client=client_3ds,
        voted_title=sample_title,
        age=22,
        gender="M",
        q3="5",
        q4=True,
        q5=False,
    )

    assert client_3ds.consoleid in str(client_3ds)
    assert ctid.tid in str(ctid)
    assert str(catalog_deps["region"]) == "North America"
    assert str(catalog_deps["parentalControl"]) == "ESRB Everyone"
    assert str(catalog_deps["descriptor"]) == "Cartoon Violence"
    assert str(catalog_deps["publisher"]) == "Nintendo"
    assert "Featured" in str(catalog_deps["category"])
    assert str(catalog_deps["genre_action"]) == "Action"
    assert str(catalog_deps["feature"]) == "StreetPass"
    assert str(t_movie) == "Trailer 1"
    assert str(catalog_deps["keyword"]) == "adventure"
    assert str(catalog_deps["language"]) == "English"
    assert str(catalog_deps["webSite"]) == "Official Site"
    assert str(catalog_deps["platform"]) == "Nintendo 3DS"
    assert sample_title.name in str(sample_title)
    assert sample_title.name in str(sample_item)
    assert str(sample_movie) == "Sample Trailer"
    assert client_3ds.consoleid in str(owned_t)
    assert sample_item.itemcode in str(owned_tik)
    assert client_3ds.consoleid in str(wished)
    assert "Notice" in str(ann)
    assert str(m) == "Welcome"
    assert str(card) == "CODE000000000001"
    assert str(sc) == "All"
    assert client_3ds.consoleid in str(vote_entry)
    assert sample_title.name in str(vote_entry)
