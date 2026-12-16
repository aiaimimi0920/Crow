"""Resume a fixed archive of NBS city-index snapshots without replacing evidence."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from . import auction_trend_reference, market_release_2026
from .market_release_2026 import decode_releases, fetch_snapshot

# Earlier pages were migrated to a common 202302 directory; those URL dates
# are not publication dates. Always read the bulletin itself.
PAGES = (
    "202302/t20230203_1901334.html",
    "202302/t20230203_1901390.html",
    "202302/t20230203_1901413.html",
    "202302/t20230203_1901425.html",
    "202302/t20230203_1901470.html",
    "202302/t20230203_1901496.html",
    "202302/t20230203_1901511.html",
    "202302/t20230203_1901546.html",
    "202302/t20230203_1901577.html",
    "202302/t20230203_1901623.html",
    "202302/t20230203_1901661.html",
    "202302/t20230203_1901676.html",
    "202302/t20230203_1901707.html",
    "202302/t20230220_1913664.html",
    "202303/t20230316_1937294.html",
    "202304/t20230415_1938658.html",
    "202305/t20230517_1939606.html",
    "202306/t20230615_1940622.html",
    "202307/t20230715_1941238.html",
    "202308/t20230816_1942026.html",
    "202309/t20230915_1942839.html",
    "202310/t20231019_1943721.html",
    "202311/t20231115_1944597.html",
    "202312/t20231215_1945561.html",
    "202401/t20240117_1946600.html",
    "202402/t20240223_1947806.html",
    "202403/t20240322_1948125.html",
    "202404/t20240416_1948557.html",
    "202405/t20240517_1950386.html",
    "202406/t20240617_1954705.html",
    "202407/t20240715_1955602.html",
    "202408/t20240815_1955978.html",
    "202409/t20240914_1956479.html",
)
SOURCES = {
    add_months(date(2021, 12, 1), i).strftime(
        "%Y-%m"
    ): "https://www.stats.gov.cn/sj/zxfb/" + page
    for i, page in enumerate(PAGES)
}
PRIOR = (
    (
        "nbs-training-202409-202512-v1.json",
        "8fd424720d68267bd3a78289ca97723abeb819585e4515159eb591af954c9133",
    ),
    (
        "nbs-training-202601-202610-v1.json",
        "b68125c2f0aa8710fb58360f5f08749d27fed189bac7beabcb66d7e5b14a1134",
    ),
)


def snapshot_path(directory: Path, month: str) -> Path:
    base = directory.resolve()
    target = base / f"nbs-table2-{month}.json"
    if (
        not base.is_relative_to(OUTPUT_ROOT.resolve())
        or target.resolve().parent != base
        or target.is_symlink()
    ):
        raise ValueError("use a dedicated local analysis directory")
    return target


def collect(directory: Path, month: str) -> bool:
    url = SOURCES[month]
    path = snapshot_path(directory, month)
    if path.exists():
        decode_releases({month: url}, [json.loads(path.read_bytes())])
        return False
    snapshot = fetch_snapshot(month, url)
    decode_releases({month: url}, [snapshot])
    encoded = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, indent=2)
    with safe_output(str(path)).open("x", encoding="utf-8", newline="\n") as out:
        out.write(encoded + "\n")
    return True


def load_series(directory: Path | None) -> tuple[list[dict], dict[str, str]]:
    """Use the two reviewed receipts, optionally preceded by all 33 older snapshots."""
    snapshots = []
    hashes = {}
    if directory is not None:
        for month in SOURCES:
            path = snapshot_path(directory, month)
            raw = path.read_bytes()
            hashes[path.name] = sha256(raw).hexdigest()
            snapshots.append(json.loads(raw))
    for filename, digest in PRIOR:
        path = OUTPUT_ROOT / filename
        if not path.resolve(strict=True).is_relative_to(OUTPUT_ROOT.resolve()):
            raise ValueError("expected local NBS receipt")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"reviewed NBS receipt changed: {filename}")
        snapshots.extend(json.loads(raw)["releases"])
        hashes[filename] = digest
    sources = {
        **(SOURCES if directory is not None else {}),
        **auction_trend_reference.SOURCES,
        **market_release_2026.SOURCES,
    }
    decode_releases(sources, snapshots)
    return snapshots, hashes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    directory = parser.parse_args().directory
    # Do not keep requesting subsequent releases if the previous page was not
    # an official bulletin. A resume verifies, but never replaces, saved files.
    written = 0
    for month in SOURCES:
        try:
            written += collect(directory, month)
        except (ValueError, OSError) as exc:
            raise RuntimeError(
                f"stopped at {month}; resume in the same directory"
            ) from exc
    print("verified", len(SOURCES), "new", written)


if __name__ == "__main__":
    main()
