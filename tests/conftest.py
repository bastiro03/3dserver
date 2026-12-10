"""Shared pytest fixtures for 3dserver unit and integration tests."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from django.test import Client
from flask.testing import FlaskClient

import main
from shopdeckdb.models import (
    Client3DS,
    Title,
    User,
    category,
    descriptor,
    feature,
    genre,
    item,
    keyword,
    language,
    movie,
    parentalControl,
    platform,
    publisher,
    region,
    webSite,
)


@pytest.fixture
def flask_client() -> FlaskClient:
    """Return a Flask test client for the SOAP and CDN blueprints."""
    app = main.create_app()
    app.config["TESTING"] = True
    return app.test_client()


@pytest.fixture
def client_3ds(db: Any) -> Client3DS:
    """Create a standard active Client3DS console record."""
    return Client3DS.objects.create(
        consoleid="123456789012",
        devicecert_consoleid="01234567",
        devicetoken="TESTDEVICETOKEN123456",
        is_terminated=False,
        balance=500,
        language="en",
        region="USA",
        country="US",
        uniquekey="UNIQUEKEY123456789012",
    )


@pytest.fixture
def catalog_deps(db: Any) -> dict[str, Any]:
    """Create shared foreign-key and M2M catalog records for titles."""
    reg = region.objects.create(region="North America", initial="USA")
    pc = parentalControl.objects.create(
        name="ESRB Everyone",
        parental_system_name="ESRB",
        parental_system_id=1,
        icon_url_normal="https://example.com/esrb-e.png",
        icon_url_small="https://example.com/esrb-e-sm.png",
        age_number=6,
        age_name="E",
    )
    desc_obj = descriptor.objects.create(name="Cartoon Violence")
    pub = publisher.objects.create(publisher_name="Nintendo")
    cat = category.objects.create(
        index=1,
        name="Featured",
        standard=True,
        icon_url="https://example.com/cat-icon.png",
        banner_url="https://example.com/cat-banner.png",
        new=True,
        order=1,
    )
    genre_action = genre.objects.create(name="Action")
    genre_rpg = genre.objects.create(name="RPG")
    kw = keyword.objects.create(name="adventure")
    lang = language.objects.create(iso_code="en", name="English")
    feat = feature.objects.create(type_number=1, name="StreetPass")
    site = webSite.objects.create(
        name="Official Site",
        webSite_name="Nintendo",
        url="https://example.com/game",
        official=True,
    )
    plat = platform.objects.create(name="Nintendo 3DS")
    return {
        "region": reg,
        "parentalControl": pc,
        "descriptor": desc_obj,
        "publisher": pub,
        "category": cat,
        "genre_action": genre_action,
        "genre_rpg": genre_rpg,
        "keyword": kw,
        "language": lang,
        "feature": feat,
        "webSite": site,
        "platform": plat,
    }


@pytest.fixture
def sample_title(catalog_deps: dict[str, Any]) -> Title:
    """Create a fully populated public Title."""
    title_obj = Title.objects.create(
        tid="0004000000123400",
        name="Super Sample Quest",
        region=catalog_deps["region"],
        parentalControl=catalog_deps["parentalControl"],
        desc="Line 1\nLine 2",
        disclaimer="Sample disclaimer",
        thumbnail_url="https://example.com/thumb1.png \\ https://example.com/thumb2.png",
        top_image_url="https://example.com/top.png",
        screenshot_upper_url="https://example.com/u1.png \\ https://example.com/u2.png",
        screenshot_lower_url="https://example.com/l1.png \\ https://example.com/l2.png",
        screenshot_merged_url="https://example.com/m1.png \\ https://example.com/m2.png",
        icon_url="https://example.com/icon.png",
        banner_url="https://example.com/banner.png",
        publisher=catalog_deps["publisher"],
        product_code="CTR-P-TEST",
        new=True,
        public=True,
        category=catalog_deps["category"],
        number_of_players="1 player",
        webSite=catalog_deps["webSite"],
        copyright="(c) Example",
        in_app_purchase=True,
        platform=catalog_deps["platform"],
        price=100,
        version=2048,
        is_not_downloadable=False,
        size=1048576,
        ticket_available=True,
        rating_score=Decimal("4.50"),
        number_of_votes=10,
        number_of_star1=0,
        number_of_star2=0,
        number_of_star3=1,
        number_of_star4=3,
        number_of_star5=6,
    )
    title_obj.genre.add(catalog_deps["genre_action"], catalog_deps["genre_rpg"])
    title_obj.descriptor.add(catalog_deps["descriptor"])
    title_obj.keyword.add(catalog_deps["keyword"])
    title_obj.language.add(catalog_deps["language"])
    title_obj.feature.add(catalog_deps["feature"])
    return title_obj


@pytest.fixture
def sample_item(sample_title: Title) -> item:
    """Create a DLC item for sample_title."""
    return item.objects.create(
        title=sample_title,
        itemcode="DLC001",
        price=50,
        limit=1,
    )


@pytest.fixture
def sample_movie(catalog_deps: dict[str, Any]) -> movie:
    """Create a sample Moflex movie."""
    return movie.objects.create(
        name="Sample Trailer",
        thumbnail_url="https://example.com/mthumb.png",
        banner_url="https://example.com/mbanner.png",
        is_3d=True,
        moflex_url="https://example.com/trailer.moflex",
        time_in_sec=90,
        category=catalog_deps["category"],
        new=True,
    )


@pytest.fixture
def webui_user(client_3ds: Client3DS) -> User:
    """Create a WebUI user linked to client_3ds."""
    user = User.objects.create_user(
        username="player1",
        email="player1@example.com",
        password="ValidPassword123!",
    )
    user.linked_ds = client_3ds
    user.save()
    return user


@pytest.fixture
def ninja_client(client_3ds: Client3DS) -> Client:
    """Return a Django test Client with an open Ninja API session."""
    client = Client()
    resp = client.post(
        "/ninja/ws/my/session/!open?_type=json",
        {"device_id": client_3ds.consoleid},
        HTTP_USER_AGENT="MINT/1.0",
    )
    assert resp.status_code == 200
    return client
