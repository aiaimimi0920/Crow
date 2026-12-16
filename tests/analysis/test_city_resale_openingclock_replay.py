"""Recheck both policy cutoffs against the archived first-parent commit history."""

import os
import subprocess
from collections import Counter
from datetime import datetime
from hashlib import sha256
from itertools import pairwise
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, load, sign, tables
from tests.analysis.test_city_resale_firstdip_replay import derive
from tests.analysis.test_city_resale_opening_replay import CODES, book, compare, days
from tests.analysis.test_city_resale_openingedge_replay import LAST as PARENT
from tests.analysis.test_city_resale_openingedge_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_openingedge_replay import checks, split
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-openingclock-20261216-v1.json"
SHA = "8f5cca6727edb5ff077fb36d9ee0efbbf42f02304bb165458be9acb0da85d726"
DATA = "docs/analysis/six-month/CITY_RESALE_OPENINGCLOCK_SOURCES_20261216.json"
HEAD = "b92b01725a0f871b987697032c92334107ba35e3"


def revision(doc):
    return load(str(ROOT.parents[1] / DATA), doc["sources"][DATA])


@pytest.mark.skipif(
    "CROW_OX_CACHE" not in os.environ or not (ROOT / LAST).exists(),
    reason="requires policy snapshots and Git history",
)
def test_independent_release_sources():
    base = Path(os.environ["CROW_OX_CACHE"])
    doc = load(LAST, SHA)
    log = subprocess.check_output(
        [
            "git",
            "-C",
            str(base / "policy.git"),
            "rev-list",
            "--timestamp",
            "--first-parent",
            HEAD,
        ]
    )
    history = [v.split() for v in log.decode().splitlines()]
    early = book(doc)
    for t, r in revision(doc).items():
        for day, q in [(t + "-12", early[t]), (r["issued_on"], r)]:
            stop = datetime.fromisoformat(day + "T00:00:00+08:00").timestamp()
            sec, h = next((s, key) for s, key in history if int(s) < stop)
            assert (
                h == q["commit"]
                and int(sec) == datetime.fromisoformat(q["date"]).timestamp()
            )
        assert sha256(f"{sec} {h}\n".encode()).hexdigest() == r["revision_sha256"]
        assert r["retrieved"] > r["issued_on"]
        assert (
            r["url"]
            == "https://raw.githubusercontent.com/OxCGRT/covid-policy-tracker/"
            + r["commit"]
            + "/"
            + r["path"]
        )
        cache = base / "revision"
        suffix = ".rev" if r["metadata_format"] == "rev-list" else ".json"
        assert sha256((cache / (t + suffix)).read_bytes()).hexdigest() == r["metadata"]
        raw = (cache / (t + ".csv")).read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        hdr = raw.split(b"\n", 1)[0].decode().strip().split(",")
        assert [hdr[i] for i in (8, 14, 16)] == r["columns"]
        observed = {}
        allowed = set(days(t))
        for line in raw.splitlines():
            if line.startswith(b"China,CHN,") and b",STATE_TOTAL," in line[:100]:
                row = line.split(b",", 18)
                k = row[3].decode()[4:]
                d = row[5].decode()
                if k in CODES and d in allowed:
                    assert (k, d) not in observed
                    observed[k, d] = "".join(
                        str(int(float(row[j]))) if row[j] else "-" for j in (8, 14, 16)
                    )
        assert {
            k: "".join(observed.get((k, d), "---") for d in sorted(allowed))
            for k in CODES
        } == r["data"]


def measure(pair):
    old, week = pair
    q = checks(old, week)
    full = "-" not in "".join(old + week)
    return {
        "complete": full,
        "edge": bool(q and q["edge"]),
        "certain": bool(q and q["certain"]),
        "week": bool(full and q["certain"]),
    }


def timing(early, updated):
    counts = Counter()
    for t, u in pairwise(sorted(early)):
        views = [split(t, r, 1) for r in (early[t], updated[t], early[u])]
        for k in CODES:
            obs = [v[k] for v in views]
            for name, (m, w) in zip(("initial", "revision", "later"), obs, strict=True):
                counts[name + "_month"] += int("-" in "".join(m))
                counts[name + "_week"] += int("-" in "".join(w))
            x, y, z = [measure(v) for v in obs]
            a, b, c = [q["complete"] for q in (x, y, z)]
            i, j, h = [q["week"] for q in (x, y, z)]
            counts.update(
                n=1,
                filled=int(c and not a),
                early_fill=int(c and b and not a),
                delayed_signal=int(h and not i),
                early_signal=int(h and j and not i),
                added=int(j and not i),
                removed=int(i and not j),
                both=int(a and b),
                revised=int(a and b and obs[0] != obs[1]),
                complete=int(b),
                lost=int(a and not b),
            )
    return counts


def decision(orig, series, prior, mapping):
    rows = {}
    for t, batch in orig.items():
        if t not in series:
            continue
        for k, r in batch.items():
            code = mapping[k]
            q = series[t][code]
            flags = ""
            if "P" in r["actions"]:
                flags = ("P" if q["edge"] else "") + (
                    "B" if prior[t][code]["edge"] else ""
                )
                flags += ("C" if q["week"] else "") + ("D" if q["certain"] else "")
            rows.setdefault(t, {})[k] = {
                "actions": flags,
                "complete": q["complete"],
                "h": q["edge"],
                "e": q["week"],
            }
    return rows


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_openingclock():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    areas = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    mapping = {city: k for k, v in CODES.items() for city in areas[v]}
    early, updated = book(doc), revision(doc)
    assert timing(early, updated) == doc["timing"]
    for s, lag in (("initial", 2), ("revision", 1)):
        z = doc["publication_proxy"][s]
        g = base[s]
        calls = {
            (w["origin"], k): c["forecast_pct"]["A"]
            for w in g["windows"]
            for k, c in w["cities"].items()
        }
        labels, orig, peers = derive(g, dates, prices, lag)
        dates_by_origin = {w["origin"][:7]: w["issued_on"] for w in g["windows"]}
        prior, policy = {}, {}
        for t in early:
            if lag == 1:
                assert dates_by_origin[t] == updated[t]["issued_on"]
            for dst, source in [
                (prior, early),
                (policy, early if lag == 2 else updated),
            ]:
                dst[t + "-12"] = {
                    k: measure(v) for k, v in split(t, source[t], lag).items()
                }
        assert policy == z["policy"]
        rows = decision(orig, policy, prior, mapping)
        control = decision(peers, policy, prior, mapping)
        assert rows == z["rows"] and control == z["control"]
        verify_stats(z, g, labels, rows)
        donors = set(g["groups"]["donors"]) - {"兰州"}
        for name, q in z["clock"].items():
            ref = name == "peers"
            keys = donors if ref else set(g["groups"][name]) - donors
            v = q["support"]
            adapted = {
                "n": v["n"],
                "complete": v["complete"],
                "pressure": v["edge"],
                "ease": v["week"],
            }
            records = control if ref else rows
            compare(
                dict(q, support=adapted), keys, records, mapping, labels, prices, calls
            )
            for tag in ("excluded", "no_beijing"):
                sample = [
                    sign(labels[t, k])
                    for t, row in records.items()
                    for k in keys.intersection(row)
                    if "P" in row[k]["actions"]
                    and (
                        k != "北京"
                        if tag == "no_beijing"
                        else policy_month(t, lag) not in ("2022-05", "2022-11")
                    )
                ]
                assert len(sample) == q[tag]["n"] and sum(sample) == q[tag]["net"]


def policy_month(t, lag):
    return (
        days(t[:7])[0 if lag == 2 else -8][:4]
        + "-"
        + days(t[:7])[0 if lag == 2 else -8][4:6]
    )
