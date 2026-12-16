"""Replay the frozen size and combination rules after closing the 2017 data gap."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS, PREVIOUS_SHA
from .city_complement import audit, union
from .city_complement_metrics import decision, summary
from .city_decay_stability import DRAWS, SEED
from .city_rolling import Clock
from .city_size_fill import extend, incremental, replicated, size_ledger
from .city_size_fill_source import PROTOCOL, PROTOCOL_SHA
from .city_size_stability import decision as vote_decision
from .city_size_stability import evaluate
from .city_size_vote import replay
from .run_city_calibration import INPUTS
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_size_vote import PRIOR, PRIOR_SHA, panels
from .run_city_wuhan_demand import VOTE, VOTE_SHA

COMPLEMENT = OUTPUT_ROOT / "city-complement-20261212-v1.json"
COMPLEMENT_SHA = "70d0f870df72c19e836187dc5646c01c1d8b348af5118e45c16bff965c933ae8"
FILL = OUTPUT_ROOT / "city-size-fill-source-20261212-v1.json"
FILL_SHA = "138238722a358467215beb3460c809850f9e1307085f9847a170ab093ce199dc"


def study(data: dict, clock: Clock, prior: dict, vote: dict, original: dict) -> dict:
    prices, old = panels(data, clock)
    bands = extend(data, clock)
    ref = prior[clock]
    frozen = original[clock]
    proxy = clock == "publication_proxy"
    sizes = {}
    for b in BANDS:
        if any(bands[b][m] != v for m, v in old[b].items()) or any(
            prices[m][0] != v[0] for m, v in bands[b].items()
        ):
            raise ValueError("unmatched previous index or release day")
        extra = frozen["calendar"][b]["revision_only"]
        sizes[b] = size_ledger(bands[b], ref["sizes"][b], extra)
    out: dict[str, dict] = {"sizes": sizes, "vote": {}}
    days = {w["origin"] for w in sizes[BANDS[0]]["initial"]["windows"]}
    paired = {
        b: {
            s: {"windows": [w for w in sizes[b][s]["windows"] if w["origin"] in days]}
            for s in STAGES
        }
        for b in BANDS
    }
    for st in STAGES:
        ws = ref["aggregate"][st]["windows"]
        prev = {b: ref["sizes"][b][st]["windows"] for b in BANDS}
        base = replay(prices, old, ws, prev)
        original_ws = frozen[st]["windows"]
        if (
            len(base) != (175 if proxy else 0)
            or base != vote[clock][st]["windows"]
            or [union(w) for w in base] != original_ws
        ):
            raise ValueError("original ledgers differ")
        full = {b: sizes[b][st]["windows"] for b in BANDS}
        matched = {b: paired[b][st]["windows"] for b in BANDS}
        if any(
            len(matched[b]) != (156 if proxy else 0)
            or len(full[b]) != (156 + int(st == "revision") if proxy else 0)
            for b in BANDS
        ):
            raise ValueError("unexpected expanded sample")
        updated = replay(prices, bands, ws, matched)
        rows = [union(w) for w in updated]
        delta = incremental(original_ws, rows)
        if len(delta["origins"]) != (8 if proxy else 0):
            raise ValueError("unexpected new input count")
        out["vote"][st] = evaluate(updated, matched)
        out[st] = {
            "windows": rows,
            "all": summary(rows),
            "original": summary(
                [w for w in rows if w["origin"][:7] >= "2012-01"], blocks=False
            ),
            "recent": summary([w for w in rows if w["origin"][:7] >= "2020-07"]),
            "added_inputs": delta,
        }
    out["calendar"] = {
        "market": audit(prices, out, AS_OF, bands),
        **{b: audit(bands[b], paired[b], AS_OF) for b in BANDS},
    }
    if out["calendar"]["market"] != frozen["calendar"]["market"]:
        raise ValueError("changed unpaired market revision")
    if not proxy:
        now = replay(
            prices, bands, [prior["forward"]], {k: [] for k in BANDS}, forward=True
        )[0]
        if {**union(now, forward=True), "clock": clock, "accuracy": None} != original[
            "forward"
        ]:
            raise ValueError("changed frozen forward call")
    return out


def checks(proxy: dict) -> dict:
    u = decision(proxy)
    v = vote_decision(proxy["vote"])
    added = {
        key: {s: replicated(s, proxy[s]["added_inputs"][key]) for s in STAGES}
        for key in ("vote", "candidate")
    }
    return {
        "original_union_gate": u,
        "original_vote_gate": v,
        "incremental_replication": added,
        "retain_union": u["eligible_for_independent_validation"]
        and all(added["candidate"].values()),
        "retain_vote": v["retain_market"] and all(added["vote"].values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    original = json.loads(_verified(COMPLEMENT, COMPLEMENT_SHA))
    fill = json.loads(_verified(FILL, FILL_SHA))
    code = original["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for name in (
        "scripts/analysis/city_size_fill.py",
        "scripts/analysis/city_size_fill_source.py",
        "scripts/analysis/run_city_size_fill.py",
        "scripts/analysis/city_bridge_source.py",
        "src/analysis/six_month/city_reference.py",
    ):
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    if (
        fill["extractor_sha256"] != code["scripts/analysis/city_size_fill_source.py"]
        or fill["protocol_sha256"] != PROTOCOL_SHA
        or fill["previous_sha256"] != PREVIOUS_SHA
    ):
        raise ValueError("unmatched size provenance")
    hashes = original["inputs"].copy()

    def read(path: Path, digest: str) -> dict:
        if hashes[path.name] != digest:
            raise ValueError("unmatched old receipt")
        return json.loads(_verified(path, digest))

    prior, vote = read(PRIOR, PRIOR_SHA), read(VOTE, VOTE_SHA)
    data = {
        k: read(*INPUTS[k])["sources"] for k in ("primary", "early", "extra", "recent")
    }
    data["fill"] = fill["sources"]
    proxy = study(data, "publication_proxy", prior, vote, original)
    return {
        "kind": "four_city_contiguous_size_replay_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**hashes, COMPLEMENT.name: COMPLEMENT_SHA, FILL.name: FILL_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "retrieval": study(data, "retrieval", prior, vote, original),
        "decision": checks(proxy),
        "forward": original["forward"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
