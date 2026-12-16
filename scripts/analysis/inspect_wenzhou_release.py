"""Inspect a public CC-BY Zenodo release without extracting or running its code."""

import argparse
import csv
import io
import json
import urllib.request
import zipfile
from collections import Counter
from datetime import datetime, timezone
from hashlib import md5, sha256
from pathlib import Path

RECORD_URL = "https://zenodo.org/api/records/15665838"
REPO_ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 5 * 1024 * 1024


def fetch(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "Crow-readiness-audit/1"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        content = response.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError("public evidence exceeds the audit size limit")
    return content


def csv_inventory(content: bytes) -> dict:
    # Do not silently guess legacy encodings or replace undecodable source bytes.
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")))
    header = next(reader)
    rows = list(reader)
    frequencies = Counter(tuple(row) for row in rows)
    return {
        "columns": header,
        "rows": len(rows),
        "malformed_width_rows": sum(len(row) != len(header) for row in rows),
        "distinct_full_rows": len(frequencies),
        "identical_full_row_extra_occurrences": sum(
            n - 1 for n in frequencies.values()
        ),
        "sha256": sha256(content).hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if not output.is_relative_to(REPO_ROOT / "artifacts" / "analysis"):
        raise ValueError("public evidence must stay in project artifacts/analysis")
    if output.exists():
        raise FileExistsError("choose a new evidence directory")
    metadata_bytes = fetch(RECORD_URL)
    metadata = json.loads(metadata_bytes)
    if metadata["metadata"]["license"]["id"] != "cc-by-4.0":
        raise ValueError("release license changed; inspect before downloading")
    files = metadata["files"]
    if len(files) != 1 or files[0]["size"] > MAX_BYTES:
        raise ValueError("release contents changed")
    archive = fetch(files[0]["links"]["self"])
    if "md5:" + md5(archive, usedforsecurity=False).hexdigest() != files[0]["checksum"]:
        raise ValueError("release checksum does not match publisher metadata")
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        members = bundle.infolist()
        if sum(item.file_size for item in members) > MAX_BYTES:
            raise ValueError("expanded release exceeds the audit size limit")
        csv_files = [item for item in members if item.filename.endswith(".csv")]
        if len(csv_files) != 1:
            raise ValueError("expected one source CSV; inspect release contents")
        inventory = csv_inventory(bundle.read(csv_files[0]))
    report = {
        "source_url": RECORD_URL,
        "doi": metadata["doi"],
        "publication_date": metadata["metadata"]["publication_date"],
        "license": metadata["metadata"]["license"]["id"],
        "license_scope": "publisher declaration for this release; not independent rights certification",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "archive_url": files[0]["links"]["self"],
        "metadata_sha256": sha256(metadata_bytes).hexdigest(),
        "archive_sha256": sha256(archive).hexdigest(),
        "members": [item.filename for item in members],
        "csv_member": csv_files[0].filename,
        "csv_inventory": inventory,
        "admitted_label_rows": 0,
        "note": "schema inventory only; no model fit, resale certification or time inference",
    }
    output.mkdir(parents=True)
    (output / "record.json").write_bytes(metadata_bytes)
    (output / "source-release.zip").write_bytes(archive)
    (output / "schema-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
