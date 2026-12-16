"""Read the pinned PBC originals; preserve printed balance precision."""

import argparse
import json
import re
import unicodedata
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from bs4 import BeautifulSoup

from src.analysis.six_month.__main__ import ROOT, safe_output

from . import city_credit_source as credit
from . import city_resale_fxbook as model
from .market_release_2026 import BEIJING
from .run_city_credit import CREDIT_SHA
from .run_city_credit_source import read
from .run_city_regime import _verified
from .run_city_resale_termsplit_source import reports

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FXBOOK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b4d1b58e98774300b447748f61004340ffa6f964e93c4f8866e75fef637002e7"


def collect(cache):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    series = {}
    for row in reports():
        m = row["observation_month"]
        raw = read(cache, m + ".html", row["source_url"])
        if any(row[k] != v for k, v in credit.extract(raw, m).items()):
            raise ValueError(f"{m}: changed PBC report")
        body = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser").get_text()
        text = unicodedata.normalize("NFKC", re.sub(r"\s+", "", body))
        try:
            values = model.parse(text, m)
        except ValueError as exc:
            raise ValueError(f"{m}: {exc}") from exc
        day = datetime.fromisoformat(row["published_at"]).astimezone(BEIJING).date()
        series[m] = {"day": str(day), **values}
    return {
        "kind": "city_resale_fxbook_source_v1",
        "historical_vintage_verified": False,
        "input_available_at": datetime.now(BEIJING).isoformat(),
        "parent_sha256": CREDIT_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "model_sha256": sha256(Path(model.__file__).read_bytes()).hexdigest(),
        "series": series,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = safe_output(args.output)
    payload = (
        json.dumps(collect(args.cache), ensure_ascii=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as f:
        f.write(payload)
    print(path, sha256(payload).hexdigest())
