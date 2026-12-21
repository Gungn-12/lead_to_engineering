"""The published A09 event/replacement samples are deterministic and self-consistent."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

E = Path(__file__).resolve().parents[3]
SAMPLES = E / "experiments" / "A09" / "samples"


def _lookup(payload, dotted):
    value = payload
    for part in dotted.split("."):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def _index():
    return json.loads((SAMPLES / "index.json").read_text(encoding="utf-8"))


def test_sample_index_lists_all_required_publication_samples():
    index = _index()
    assert index["module_version"] == "A09-B6-R1"
    assert index["contract_version"] == "1.0.0"
    assert index["evidence_level"] == "synthetic_interface_sample"
    files = [item["file"] for item in index["samples"]]
    assert len(files) == 24
    for required in (
        "single_event",
        "merged_split_historical",
        "merged_split_deployment",
        "duplicate_message",
        "parent_child_replacement",
        "bilateral_sync_one_event",
        "vision_optional_candidate",
        "pairing_receipt_replay",
        "a13_vision_multisource_dedupe",
        "a13_occlusion_main_independent",
        "a13_no_vision_and_vision_only",
        "a15_sync_pairs",
        "a15_alternating_side_counts",
        "a15_unpaired_empty_side",
    ):
        assert any(required in name for name in files), required


def test_every_sample_expected_equals_actual_and_record_assertions_hold():
    index = _index()
    for item in index["samples"]:
        payload = json.loads((SAMPLES / item["file"]).read_text(encoding="utf-8"))
        assert payload["sample_id"] == item["sample_id"]
        assert payload["evidence_level"] == "synthetic_interface_sample"
        assert payload["expected_equals_actual"] is True
        assert len(payload["steps"]) == item["steps"]
        for step in payload["steps"]:
            assert step["expected"] == step["actual"]
            assert step["expected"]["counts"]["completed_roundtrip"] >= 0
        for assertion in payload["discrete_assertions"]:
            step = payload["steps"][assertion["step"] - 1]
            assert _lookup(step["actual"], assertion["path"]) == assertion["equals"]
        from smartmuscle.core import validate_record

        for step in payload["steps"]:
            for record in step["actual"].get("repetition_records", []):
                assert validate_record(record).valid, (payload["sample_id"], record["id"])
            for record in step["actual"].get("bilateral_group_records", []):
                assert validate_record(record).valid, (payload["sample_id"], record["id"])


def test_rebuilding_samples_from_current_code_reproduces_the_files():
    spec = importlib.util.spec_from_file_location(
        "a09_build_samples", E / "experiments" / "A09" / "build_samples.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    rebuilt = [sample.export() for sample in module.build_all()]
    index = _index()
    for payload, item in zip(rebuilt, index["samples"]):
        on_disk = json.loads((SAMPLES / item["file"]).read_text(encoding="utf-8"))
        assert payload == on_disk
