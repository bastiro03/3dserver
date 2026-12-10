"""Tests for CiaMassConvertor/cia-helper.py."""

from __future__ import annotations

import importlib.util
from io import BytesIO
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from pyctr.crypto.engine import BootromNotFoundError
from pyctr.type.cia import CIASection, InvalidCIAError

CIA_HELPER_PATH = Path(__file__).resolve().parent.parent / "CiaMassConvertor" / "cia-helper.py"


def _load_cia_helper() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cia_helper", CIA_HELPER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeCIAReader:
    def __init__(self, sections: dict[CIASection, bytes], chunks: list[SimpleNamespace]) -> None:
        self._sections = sections
        app_title = SimpleNamespace(
            short_desc="Test Game",
            long_desc="Test Game Long Description",
            publisher="Test Publisher",
        )
        icon = SimpleNamespace(get_app_title=lambda _lang: app_title)
        app_content = SimpleNamespace(
            exefs=SimpleNamespace(icon=icon),
            product_code="CTR-P-TEST",
        )
        self.tmd = SimpleNamespace(
            title_id="0004000000123400",
            title_version=2048,
            chunk_records=chunks,
        )
        self.contents = {
            chunk.cindex: (app_content if chunk.cindex == CIASection.Application else object())
            for chunk in chunks
        }
        self.total_size = sum(len(data) for data in sections.values())

    def __enter__(self) -> _FakeCIAReader:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def open_raw_section(self, section: CIASection) -> BytesIO:
        return BytesIO(self._sections[section])


def test_extract_cia_handles_missing_manual_with_download_play(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: CIA with Application + DownloadPlayChild (no Manual) extracts by cindex."""
    cia_helper = _load_cia_helper()
    fake_cia_file = tmp_path / "game.cia"
    fake_cia_file.write_bytes(b"CIA")

    chunks = [
        SimpleNamespace(cindex=CIASection.Application, id="0000000a"),
        SimpleNamespace(cindex=CIASection.DownloadPlayChild, id="0000000c"),
    ]
    sections = {
        CIASection.Application: b"APP_BYTES",
        CIASection.DownloadPlayChild: b"DLP_BYTES",
        CIASection.TitleMetadata: b"TMD_BYTES",
    }

    monkeypatch.setattr(
        cia_helper,
        "CIAReader",
        lambda _fp: _FakeCIAReader(sections, chunks),
    )

    out_dir = cia_helper.extract_cia(fake_cia_file, output_dir=tmp_path / "cdn")
    assert out_dir == tmp_path / "cdn" / "0004000000123400"
    assert (out_dir / "0000000A.app").read_bytes() == b"APP_BYTES"
    assert (out_dir / "0000000C.app").read_bytes() == b"DLP_BYTES"
    assert (out_dir / "tmd.bin").read_bytes() == b"TMD_BYTES"


def test_cia_helper_cli_error_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cia_helper = _load_cia_helper()

    assert cia_helper.main([]) == 1
    assert "Usage:" in capsys.readouterr().err

    assert cia_helper.main([str(tmp_path / "missing.cia")]) == 1
    assert "does not exist" in capsys.readouterr().err

    existing = tmp_path / "bad.cia"
    existing.write_bytes(b"not a cia")

    def _raise_invalid(_fp: Any) -> Any:
        raise InvalidCIAError("bad")

    monkeypatch.setattr(cia_helper, "CIAReader", _raise_invalid)
    assert cia_helper.main([str(existing)]) == 1
    assert "not a CIA" in capsys.readouterr().err

    def _raise_bootrom(_fp: Any) -> Any:
        raise BootromNotFoundError("boot9.bin")

    monkeypatch.setattr(cia_helper, "CIAReader", _raise_bootrom)
    assert cia_helper.main([str(existing)]) == 1
    assert "boot9.bin" in capsys.readouterr().err
