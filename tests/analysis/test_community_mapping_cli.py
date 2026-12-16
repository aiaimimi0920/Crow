"""Model entrypoints use the reviewed identity envelope; no live data or scores."""

import json
from hashlib import sha256

import pytest
from community_mapping_fixtures import auction_payload, mapped_payload

from src.analysis.six_month import __main__ as cli
from src.analysis.six_month import inference


def write_payload(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_train_save_predict_envelope_keeps_two_distinct_cells(tmp_path, monkeypatch):
    payload = mapped_payload()
    source = write_payload(tmp_path / "input.json", payload)
    auctions = write_payload(tmp_path / "auctions.json", auction_payload(payload))
    originals = {path: path.read_bytes() for path in (source, auctions)}
    model_path, output = tmp_path / "model.json", tmp_path / "predictions.json"
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "six_month",
            "train",
            "--input",
            str(source),
            "--origins",
            "2022-07-31",
            "--cutoff",
            "2023-07-31",
            "--output",
            str(model_path),
        ],
    )
    cli.main()
    artifact = json.loads(model_path.read_text(encoding="utf-8"))
    assert artifact["synthetic"] is True
    assert artifact["training_cities"] == ["武汉"]
    assert artifact["trained_rows"] == 2
    assert artifact["training_input_sha256"] == sha256(originals[source]).hexdigest()

    monkeypatch.setattr(
        "sys.argv",
        [
            "six_month",
            "predict",
            "--model",
            str(model_path),
            "--input",
            str(auctions),
            "--origin",
            "2023-07-31",
            "--output",
            str(output),
        ],
    )
    cli.main()
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["evidence"] == "synthetic_pipeline_test_only"
    assert report["ordinary_resale_input_required"] is False
    assert len(report["predictions"]) == 2
    assert {row["group"][2] for row in report["predictions"]} == {
        "synthetic:community:一期",
        "synthetic:community:二期",
    }
    assert report["input_sha256"] == sha256(originals[auctions]).hexdigest()
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    assert not (tmp_path / "real-holdout-receipt.json").exists()
    assert not (tmp_path / "synthetic-holdout-receipt.json").exists()


@pytest.mark.parametrize("command", ["train", "evaluate", "holdout"])
def test_unmapped_input_stops_before_fit_and_does_not_create_report(
    tmp_path, monkeypatch, command
):
    payload = mapped_payload()
    payload["transactions"][0]["phase"] = "unreviewed phase"
    source = write_payload(tmp_path / "invalid.json", payload)
    output = tmp_path / "result.json"
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail("unreviewed identity reached model execution")

    monkeypatch.setattr(inference, "fit", forbidden)
    monkeypatch.setattr(cli, "backtest", forbidden)
    extra = (
        ["--cutoff", "2023-07-31"]
        if command == "train"
        else ["--cutoffs", "2023-07-31", "--as-of", "2024-02-01"]
    )
    if command == "holdout":
        extra += ["--holdout", "--frozen-protocol", str(tmp_path / "not-read.json")]
    monkeypatch.setattr(
        "sys.argv",
        [
            "six_month",
            "evaluate" if command == "holdout" else command,
            "--input",
            str(source),
            "--origins",
            "2022-07-31,2023-07-31",
            *extra,
            "--output",
            str(output),
        ],
    )
    with pytest.raises(ValueError, match="no exact reviewed"):
        cli.main()
    assert not output.exists()
    assert not (tmp_path / "real-holdout-receipt.json").exists()
    assert not (tmp_path / "synthetic-holdout-receipt.json").exists()
