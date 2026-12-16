"""One dated 68-city shadow receipt. Offline verification never issues a new call."""

import argparse
import json
import re
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_resale_november import check_shadow, evaluate, forecast, parse
from .market_release_2026 import BEIJING
from .run_city_regime import _verified

OUTPUT = OUTPUT_ROOT / "city-resale-november-20261215-v1.json"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NOVEMBER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "4538a97bda51890b37fd8a290f4810954c2757a6f42b95b045de32522e6afb3a"
PRIOR = "city-resale-termbox-20261215-v1.json"
REVISION = "city-forward-20261212-revision-v1.json"
INPUTS = {
    PRIOR: "00941a966689a233a90314600dca8c6585a6bdc2d8a1f5b9106de46c5e54e5c2",
    REVISION: "668cdeb2265364501c4d54607f5cad083971dddd03deaa35edb1a3b8076af218",
}


def load(name, digest):
    return json.loads(_verified(OUTPUT_ROOT / name, digest))


def assemble(raw, stamp):
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = load(PRIOR, INPUTS[PRIOR])
    receipt = load(REVISION, INPUTS[REVISION])
    source = receipt["revision"]["source"]
    if (
        stamp.tzinfo != BEIJING
        or str(stamp.date()) != "2026-12-15"
        or stamp > datetime.now(BEIJING)
        or stamp < datetime.fromisoformat(receipt["revision"]["revised_at"])
    ):
        raise ValueError("not a same-day post-release shadow")
    inputs = INPUTS.copy()
    code = {}
    for mod in (
        "city_direction",
        "city_direction_metrics",
        "city_rolling",
        "city_transfer_tables",
        "city_newhome_dual_source",
        "run_city_pivot",
    ):
        name = f"scripts/analysis/{mod}.py"
        code[name] = parent["code_sha256"][name]
    code.update(receipt["source_code_sha256"])
    name = "city-precision-20261212-v1.json"
    inputs[name] = receipt["initial_sha256"]
    code.update(load(name, inputs[name])["code_sha256"])
    for name, h in code.items():
        _verified(ROOT / name, h)
    for mod in ("city_resale_november", "run_city_resale_november"):
        name = f"scripts/analysis/{mod}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    panel: dict[str, dict] = {}
    days: dict[str, str] = {}
    groups = {}
    for group, tag in (("joint", "dual-source"), ("market16", "reference")):
        name = f"city-resale-{tag}-20261213-v1.json"
        inputs[name] = parent["inputs"][name]
        data = load(name, inputs[name])
        if datetime.fromisoformat(data["input_available_at"]) > stamp:
            raise ValueError("unavailable price input")
        members = groups[group] = sorted(
            parent["publication_proxy"]["initial"]["groups"][group]
        )
        for r in data["sources"][-13:]:
            m = r["observation_month"]
            if (
                sorted(r["ticks"]) != members
                or days.setdefault(m, r["public_by_day"]) != r["public_by_day"]
            ):
                raise ValueError("different prices or release date")
            panel.setdefault(m, {}).update({k: r["ticks"][k][0] for k in members})
    groups["primary"] = list(TRAIN_CITIES)
    groups["other48"] = sorted(set(groups["joint"]) - set(TRAIN_CITIES))
    keys = sorted(panel["2026-10"])
    ticks = parse(raw, source, keys)
    if {k: ticks[k] / 10 for k in TRAIN_CITIES} != source["city_indices"]:
        raise ValueError("wrong four-city anchor")
    days["2026-11"] = source["published_at"][:10]
    panel["2026-11"] = ticks
    replay = {}
    for version, at, end in (
        ("initial", "2026-05-12", "2026-03"),
        ("revision", days["2026-04"], "2026-04"),
    ):
        calls = forecast(panel, days, at, end)
        replay[version] = {
            "issued_on": at,
            "reference_month": end,
            **evaluate(calls, panel, groups),
        }
    new = forecast(panel, days, str(stamp.date()), "2026-11")
    check_shadow(new, receipt)
    return {
        "kind": "november_replay_and_shadow_v1",
        "sources": {PROTOCOL: PROTOCOL_SHA},
        "code_sha256": code,
        "inputs": inputs,
        "source": source,
        "november_ticks": ticks,
        "groups": groups,
        "publication_proxy": replay,
        "replay_months": ["2026-06", "2026-11"],
        "shadow": {
            "issued_at": stamp.isoformat(),
            "target_months": ["2027-01", "2027-06"],
            "cities": new,
            "accuracy": None,
        },
        "verified_forecast_accuracy": None,
    }


def encode(doc):
    return (
        json.dumps(doc, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()


def execute(bulletin, digest):
    with bulletin.open("rb") as f:
        raw = f.read(2000001)
    if len(raw) > 2000000:
        raise ValueError("oversized bulletin")
    if digest is not None:
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid digest")
        saved = _verified(OUTPUT, digest)
        stamp = datetime.fromisoformat(json.loads(saved)["shadow"]["issued_at"])
        if encode(assemble(raw, stamp)) != saved:
            raise ValueError("different receipt")
        return digest
    out = safe_output(str(OUTPUT))
    data = encode(assemble(raw, datetime.now(BEIJING)))
    with out.open("xb") as f:
        f.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--bulletin", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", action="store_true")
    mode.add_argument("--verify")
    args = parser.parse_args()
    print(execute(args.bulletin, args.verify))
