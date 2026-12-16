"""Capture the last policy update before each first price release, not after it."""

import argparse
import json
import re
from datetime import UTC, date, datetime, timedelta
from hashlib import file_digest, sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_resale_opening_source import MONTHS, RAW, ZONE, extract
from .run_city_regime import _verified
from .run_city_resale_opening import PARENT, PARENT_SHA
from .run_city_resale_origintrace import PANEL


def validate(meta, stamp, month, issued):
    if (
        meta["origin"] != month
        or meta["date"] != stamp
        or datetime.fromisoformat(stamp).astimezone(ZONE).date()
        != date.fromisoformat(issued) - timedelta(days=1)
        or not re.fullmatch("[a-f0-9]{40}", meta["commit"])
        or meta["path"]
        not in (
            "data/OxCGRT_latest.csv",
            "data/China/OxCGRT_CHN_latest%20LEGACY.csv",
            "data/China/OxCGRT_CHN_latest.csv",
        )
    ):
        raise ValueError("unexpected revision snapshot")


def build(cache):
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    panel = json.loads(_verified(OUTPUT_ROOT / PANEL, doc["inputs"][PANEL]))[
        "publication_proxy"
    ]["revision"]
    issue = {w["origin"][:7]: w["issued_on"] for w in panel["windows"]}
    book = {}
    for month in MONTHS:
        meta = json.loads((cache / (month + ".meta")).read_bytes())
        revision = (cache / (month + ".rev")).read_bytes()
        seconds, commit = revision.decode("ascii").split()
        stamp = (
            datetime.fromtimestamp(int(seconds), UTC).isoformat().replace("+00:00", "Z")
        )
        validate(meta, stamp, month, issue[month])
        api = cache / (month + ".json")
        raw = api.read_bytes() if api.exists() else revision
        if api.exists():
            (record,) = json.loads(raw)
            if (
                record["sha"] != commit
                or record["commit"]["committer"]["date"] != stamp
            ):
                raise ValueError("different revision sources")
        path = cache / (month + ".csv")
        with path.open("rb") as f:
            digest = file_digest(f, "sha256").hexdigest()
        if (
            commit != meta["commit"]
            or sha256(raw).hexdigest() != meta["metadata"]
            or digest != meta["sha256"]
        ):
            raise ValueError("snapshot mismatch: " + month)
        cols, data = extract(path, month)
        book[month] = {
            **meta,
            "metadata_format": "api" if api.exists() else "rev-list",
            "revision_sha256": sha256(revision).hexdigest(),
            "url": RAW + meta["commit"] + "/" + meta["path"],
            "issued_on": issue[month],
            "columns": cols,
            "data": data,
        }
    return book


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = json.dumps(build(args.cache), ensure_ascii=False, indent=2) + "\n"
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(sha256(payload.encode()).hexdigest())
