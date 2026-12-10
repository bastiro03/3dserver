#!/usr/bin/env python3
"""CLI utility to inspect a Nintendo 3DS CIA archive and extract CDN content files."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from pyctr.crypto.engine import BootromNotFoundError
from pyctr.type.cia import CIAReader, CIASection, InvalidCIAError

_OPTIONAL_SECTIONS: tuple[tuple[CIASection, str], ...] = (
    (CIASection.Manual, "a manual"),
    (CIASection.DownloadPlayChild, "a download play app"),
)


def _write_section(cia: CIAReader, section: CIASection, dest: Path) -> None:
    """Stream a raw CIA section directly to disk."""
    with cia.open_raw_section(section) as src, dest.open("wb") as dst:
        shutil.copyfileobj(src, dst)


def extract_cia(cia_path: Path, output_dir: Path = Path("cdn")) -> Path:
    """Extract TMD and content .app files from a CIA archive into output_dir/<TITLE_ID>."""
    with cia_path.open("rb") as cia_file, CIAReader(cia_file) as cia:
        title_id = cia.tmd.title_id.upper()
        print("Welcome to CIA Helper! This tool is designed to help you add a content to 3dServer.")
        print(
            "If the title needs to be downloaded with a redeemable card, "
            "please make the id like: 50000000000000"
        )
        print("Title ID:", title_id)
        print("Title Version:", int(cia.tmd.title_version))

        app = cia.contents[CIASection.Application]
        app_title = app.exefs.icon.get_app_title("English")
        print("Application Title:", app_title.short_desc)
        print("Application Description:", app_title.long_desc)
        print("Application Publisher:", app_title.publisher)
        print("Product code:", app.product_code)
        print("Size:", cia.total_size)

        chunks_by_index = {
            chunk.cindex: chunk for chunk in cia.tmd.chunk_records if chunk.cindex in cia.contents
        }
        cia_folder = output_dir / title_id
        cia_folder.mkdir(parents=True, exist_ok=True)

        app_chunk = chunks_by_index.get(CIASection.Application)
        if app_chunk is None:
            raise InvalidCIAError("CIA is missing an Application chunk record.")
        _write_section(cia, CIASection.Application, cia_folder / f"{app_chunk.id.upper()}.app")

        for section, label in _OPTIONAL_SECTIONS:
            chunk = chunks_by_index.get(section)
            if chunk is not None:
                filename = f"{chunk.id.upper()}.app"
                _write_section(cia, section, cia_folder / filename)
                print(f"Note: {label} has been found and extracted to {filename}.")

        _write_section(cia, CIASection.TitleMetadata, cia_folder / "tmd.bin")
        print("Have a great day!")
        return cia_folder


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for extracting a CIA file into the local cdn/ directory."""
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("Usage: ./cia-helper.py [cia file]", file=sys.stderr)
        return 1

    try:
        extract_cia(Path(args[0]))
    except BootromNotFoundError:
        print(
            "Necessary files were not found. Please create a '3ds' directory in your "
            "home folder and put boot9.bin in it.",
            file=sys.stderr,
        )
        return 1
    except FileNotFoundError:
        print("Your file does not exist.", file=sys.stderr)
        return 1
    except InvalidCIAError:
        print("Your file is not a CIA.", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"I/O error while processing CIA: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
