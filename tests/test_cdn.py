"""Tests for CCS/CDN download endpoints and path-traversal security."""

from __future__ import annotations

from pathlib import Path

import pytest
from flask.testing import FlaskClient

import assetcdn
import cdn
from shopdeckdb.models import Client3DS, Title, ownedTitle


@pytest.mark.django_db
def test_download_tmd_streams_binary_and_updates_owned_version(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_title: Title,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cdn, "CDN_ROOT", tmp_path)
    title_dir = tmp_path / sample_title.tid
    title_dir.mkdir()
    (title_dir / "tmd.bin").write_bytes(b"\x01\x02TMD_DATA")

    owned = ownedTitle.objects.create(
        title=sample_title,
        ticketid="0004000000000001",
        version=1024,
        owner=client_3ds,
    )

    resp = flask_client.get(
        f"/ccs/download/{sample_title.tid}/tmd.{sample_title.version}",
        query_string={"deviceId": client_3ds.consoleid},
    )
    assert resp.status_code == 200
    assert resp.headers["Content-Type"] == "application/octet-stream"
    assert resp.data == b"\x01\x02TMD_DATA"

    owned.refresh_from_db()
    assert owned.version == sample_title.version


@pytest.mark.django_db
def test_download_tmd_error_cases(
    flask_client: FlaskClient,
    client_3ds: Client3DS,
    sample_title: Title,
) -> None:
    assert flask_client.get("/ccs/download/UNKNOWN000000000/tmd.1024").data == b"Error"
    assert flask_client.get(f"/ccs/download/{sample_title.tid}/tmd.1024").data == b"Error"
    assert (
        flask_client.get(
            f"/ccs/download/{sample_title.tid}/tmd.1024",
            query_string={"deviceId": "000000000000"},
        ).data
        == b"Error"
    )
    # Valid device, valid title, but not owned -> error
    assert (
        flask_client.get(
            f"/ccs/download/{sample_title.tid}/tmd.1024",
            query_string={"deviceId": client_3ds.consoleid},
        ).data
        == b"error"
    )


def test_download_app_and_path_traversal_blocked(
    flask_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cdn_dir = tmp_path / "cdn"
    cdn_dir.mkdir()
    secret_file = tmp_path / "secret.app"
    secret_file.write_bytes(b"TOP_SECRET")

    title_dir = cdn_dir / "0004000000123400"
    title_dir.mkdir()
    (title_dir / "00000000.app").write_bytes(b"APP_CONTENT")

    monkeypatch.setattr(cdn, "CDN_ROOT", cdn_dir)

    ok_resp = flask_client.get("/ccs/download/0004000000123400/00000000")
    assert ok_resp.status_code == 200
    assert ok_resp.headers["Content-Type"] == "application/octet-stream"
    assert ok_resp.data == b"APP_CONTENT"

    # Security regression: traversal via .. or encoded separators must be blocked.
    for traversal_url in (
        "/ccs/download/..%2F/secret",
        "/ccs/download/0004000000123400/..%2F..%2Fsecret",
        "/ccs/download/../secret",
        "/ccs/download/0004000000123400/..secret",
    ):
        resp = flask_client.get(traversal_url, follow_redirects=True)
        assert b"TOP_SECRET" not in resp.data
        assert resp.data == b"error" or resp.status_code == 404

    assert cdn._resolve_cdn_file("..", "secret.app") is None
    assert cdn._resolve_cdn_file("0004000000123400", "../../secret.app") is None
    assert (
        cdn._resolve_cdn_file("0004000000123400", "00000000.app")
        == (title_dir / "00000000.app").resolve()
    )


def test_assetcdn_serves_files_and_blocks_path_traversal(
    flask_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asset_dir = tmp_path / "assetcdn"
    asset_dir.mkdir()
    nested = asset_dir / "icons"
    nested.mkdir()
    (nested / "logo.bin").write_bytes(b"ICON_BYTES")
    (tmp_path / "secret.txt").write_bytes(b"SECRET_ASSET")

    monkeypatch.setattr(assetcdn, "ASSET_CDN_ROOT", asset_dir)

    ok_resp = flask_client.get("/assets/icons/logo.bin")
    assert ok_resp.status_code == 200
    assert ok_resp.data == b"ICON_BYTES"

    missing_resp = flask_client.get("/assets/icons/missing.bin")
    assert missing_resp.status_code == 404

    for traversal_url in (
        "/assets/../secret.txt",
        "/assets/..%2Fsecret.txt",
        "/assets/icons/../../secret.txt",
    ):
        resp = flask_client.get(traversal_url, follow_redirects=True)
        assert b"SECRET_ASSET" not in resp.data
        assert resp.status_code == 404

    assert assetcdn._resolve_asset_file("../secret.txt") is None
    assert assetcdn._resolve_asset_file("icons/../../secret.txt") is None
    assert assetcdn._resolve_asset_file("icons\\logo.bin") is None
    assert assetcdn._resolve_asset_file("/etc/passwd") is None
    assert assetcdn._resolve_asset_file("icons/logo.bin") == (nested / "logo.bin").resolve()
