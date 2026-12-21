"""Config snapshot, contract adapters, profile catalogue and public exports."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

import smartmuscle.emg_features as ef
from smartmuscle.core import validate_record
from smartmuscle.emg_features import (
    CONFIG_VERSION,
    CONTRACT_VERSION,
    DEFAULT_CONFIG,
    FEATURE_VERSION,
    MDF_PROFILES,
    MODULE_VERSION,
    EmgFeatureConfig,
    config_from_mapping,
    get_profile,
    load_config,
    phase_evidence_record,
    phase_feature_spec,
    phase_features,
    phase_metric_records,
    profile_catalog,
    whole_session_emg,
    whole_session_feature_spec,
    whole_session_features,
)
from smartmuscle.emg_features.profiles import (
    assert_catalog_fingerprint,
    profile_contract_path,
    profile_contract_sha256,
)
from a07_helpers import ROOT, clean_quality, make_signal, phase


def _result():
    sig = make_signal(1500, session_id="sess-1", set_id="set-1", rep_id="rep-1")
    return phase_features(
        sig, phase(100.0, 612.0, "concentric", phase_id="phase-1"), clean_quality()
    )


def _ws_signals():
    n = 5000
    t = np.arange(n) / 500.0
    emg = 20.0 * np.sin(2.0 * np.pi * 80.0 * t)
    k = n // 10
    flex = 5.0 + 2.0 * np.sin(np.arange(k) / 20.0)
    return {"emg": emg, "flex": flex}


def test_config_snapshot_matches_code_defaults_and_carries_units_provenance():
    cfg = load_config()
    assert cfg == DEFAULT_CONFIG
    assert cfg.config_version == CONFIG_VERSION
    doc = json.loads((ROOT / "configs" / "A07" / "emg_features.v1.json").read_text(encoding="utf-8"))
    assert doc["parameters"] == DEFAULT_CONFIG.to_dict()
    registry = doc["parameter_registry"]
    assert set(registry) == set(DEFAULT_CONFIG.to_dict())
    for name, item in registry.items():
        assert set(item) >= {"unit", "source", "validation_status"}, name
        assert all(isinstance(v, str) and v for v in item.values()), name
    assert doc["owner"] == "A07"
    assert doc["mdf_profile_contract"]["sha256"] == profile_contract_sha256()
    # invalid config values fail rather than silently accepting them
    with pytest.raises(ValueError):
        EmgFeatureConfig(sampling_rate_hz=1000.0)
    with pytest.raises(ValueError):
        EmgFeatureConfig(envelope_window_samples=24)
    with pytest.raises(ValueError):
        config_from_mapping({"not_a_real_parameter": 1})


def test_contract_mdf_profile_catalogue_is_read_not_modified():
    contracts = json.loads((ROOT / "contracts" / "v1" / "mdf_profiles.json").read_text(encoding="utf-8"))
    catalog = profile_catalog()
    assert catalog == contracts["profiles"]
    assert set(catalog) == set(MDF_PROFILES) == {"history_bin256", "app_legacy", "welch_v04"}
    assert catalog["welch_v04"]["interpolation_endpoints_hz"] == [20, 60, 120, 210]
    assert catalog["welch_v04"]["band_hz"] == [20, 210]
    assert catalog["history_bin256"]["frequency_rule"] == "first_discrete_bin_at_or_above_half_cumulative_power"
    assert catalog["app_legacy"]["band_hz_at_500"] == [20, 225]
    assert get_profile("welch_v04")["window_samples"] == 256
    with pytest.raises(ef.EmgFeatureError) as excinfo:
        get_profile("not_a_profile")
    assert excinfo.value.code == "unknown_mdf_profile"
    fp = assert_catalog_fingerprint()
    assert fp["matches"] is True
    assert fp["actual_sha256"] == profile_contract_sha256()
    assert fp["actual_sha256"] == "9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71"
    assert profile_contract_path().name == "mdf_profiles.json"


def test_metric_objects_have_minimum_fields_and_no_nan():
    result = _result()
    for name, metric in result.metrics.items():
        d = metric.to_dict()
        assert set(d) == {"value", "unit", "quality", "status", "reason", "source_ids", "version"}
        assert d["status"] in {"available", "unavailable", "pending"}
        assert 0.0 <= d["quality"] <= 1.0
        assert isinstance(d["unit"], str) and d["unit"]
        assert d["version"] == FEATURE_VERSION
        assert list(d["source_ids"]) == ["emg-1"]
        if d["status"] == "available":
            assert d["value"] is not None and math.isfinite(d["value"])
        else:
            assert d["value"] is None and d["reason"]
    assert result.metrics["mdf_hz"].unit == "Hz"
    assert result.metrics["rms_uv"].unit == "uV"
    assert result.metrics["cog_pct"].unit == "%"
    assert result.metrics["top10_energy_ratio"].unit == "1"
    # A missing metric keeps the same required fields, with null value + reason.
    short = phase_features(make_signal(1500), phase(0.0, 510.0), clean_quality())
    m = short.metrics["mdf_hz"].to_dict()
    assert m["value"] is None and m["status"] == "unavailable" and m["reason"] == "window_too_short"


def test_phase_metric_and_evidence_records_validate_against_a01_contract():
    result = _result()
    records = phase_metric_records(result, id_prefix="a07-test", revision=1)
    assert len(records) == len(result.metrics)
    for record in records:
        v = validate_record(record)
        assert v.valid, v.to_dict()
        assert record["record_type"] == "metric"
        assert record["scope"]["window"] == {"start_ms": 100.0, "end_ms": 612.0}
        assert record["scope"]["phase_id"] == "phase-1"
        assert record["scope"]["rep_id"] == "rep-1"

    evidence = phase_evidence_record(result, record_id="a07-phase-ev-1", revision=1)
    v = validate_record(evidence)
    assert v.valid, v.to_dict()
    assert evidence["kind"] == "phase_emg_features"
    assert evidence["feature_spec"] == phase_feature_spec(result)
    assert evidence["feature_spec"]["feature_scope"] == "phase"
    assert evidence["feature_spec"]["mdf_profile"] == "welch_v04"
    assert evidence["feature_spec"]["feature_version"] == FEATURE_VERSION
    assert evidence["status"] == "available"
    # an unavailable phase result still gives a schema-valid evidence record
    short = phase_features(make_signal(1500), phase(0.0, 510.0), clean_quality())
    ev2 = phase_evidence_record(short, record_id="a07-phase-ev-short", revision=1)
    assert validate_record(ev2).valid
    assert ev2["status"] == "available"  # amplitude exists, MDF metric is intentionally null


def test_whole_session_feature_spec_validates_as_contract_evidence():
    signals = _ws_signals()
    rep = {"start_ms": 1000.0, "end_ms": 2000.0, "rep_id": "rep-1", "session_id": "sess-1", "set_id": "set-1"}
    provider = whole_session_features(rep, signals)
    detailed = whole_session_emg(rep, signals)
    record = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": "a07-whole-session-emg-1",
        "revision": 1,
        "source_ids": ["emg-1"],
        "event_time_ms": 1000.0,
        "available_at_ms": 2000.0,
        "revision_time_ms": 2000.0,
        "kind": "whole_session_emg_features",
        "subject_ids": ["rep-1"],
        "interval": {"start_ms": 1000.0, "end_ms": 2000.0},
        "quality": 1.0,
        "status": "available",
        "feature_spec": whole_session_feature_spec(),
        "payload": {
            "feature_vector_names": provider["names"],
            "feature_vector": provider["values"],
        },
    }
    v = validate_record(record)
    assert v.valid, v.to_dict()
    assert record["feature_spec"]["feature_scope"] == "whole_session"
    assert record["feature_spec"]["feature_id"] == "a10_emg_flex_lr_14d_whole_session"
    assert record["feature_spec"]["feature_version"] == "2.0.0+welch-v04"
    assert record["feature_spec"]["branch"] == "raw"
    assert len(detailed["values"]) == 14


def test_scope_labels_differ_between_phase_and_whole_session_specs():
    phase_spec = phase_feature_spec(_result())
    ws_spec = whole_session_feature_spec()
    assert phase_spec["feature_scope"] == "phase"
    assert ws_spec["feature_scope"] == "whole_session"
    assert phase_spec["feature_id"] != ws_spec["feature_id"]
    assert phase_spec["feature_version"] != ws_spec["feature_version"]
    assert phase_spec["mdf_profile"] == ws_spec["mdf_profile"] == "welch_v04"
    assert phase_spec["branch"] == "filtered" and ws_spec["branch"] == "raw"


def test_public_exports_and_versions_exist_and_are_consistent():
    for name in (
        "process_emg", "phase_features", "trend_by_phase", "whole_session_features",
        "whole_session_emg", "welch_v04", "history_bin256", "app_legacy",
        "EmgProcessState", "EmgChunk", "EmgSignal", "phase_evidence_record",
        "phase_metric_records", "wavelet_band_energies", "theil_sen",
    ):
        assert hasattr(ef, name), name
    assert MODULE_VERSION == "A07-B5-R1"
    assert CONTRACT_VERSION == "1.0.0"
    assert CONFIG_VERSION == "A07-CFG-B5-R1"
    assert ef.__contract_version__ == CONTRACT_VERSION
    assert ef.__version__ == MODULE_VERSION


def test_a12_phase_feature_sample_is_physical_time_and_reproduces():
    sample = json.loads(
        (ROOT / "experiments" / "A07" / "samples" / "a12_phase_feature_sample.v1.json").read_text(encoding="utf-8")
    )
    result = sample["result"]
    assert result["status"] == "available"
    assert result["start_ms"] == 10300.0 and result["end_ms"] == 11200.0
    env = result["envelope"]
    assert sample["checks"]["n_envelope_points"] == 86
    assert env["time_ms"][0] == 10325.0
    assert env["time_ms"][-1] == 11175.0
    assert np.allclose(np.diff(np.asarray(env["time_ms"], dtype=float)), 10.0)
    assert env["window_start_ms"][0] == 10300.0
    assert env["window_end_ms"][0] == 10350.0
    assert result["spectrum"]["window_start_ms"] == [10300.0, 10556.0]
    assert result["spectrum"]["n_windows"] == 2
    assert result["metrics"]["mdf_hz"]["value"] is not None
    assert result["metrics"]["mdf_hz"]["unit"] == "Hz"
    assert result["metrics"]["cog_pct"]["unit"] == "%"
    # time stamps are absolute session ms (start 10000), not offsets from zero
    assert min(env["window_start_ms"]) >= 10300.0 and max(env["window_end_ms"]) <= 11200.0

    from smartmuscle.emg_features import EmgChunk, EmgProcessState, process_emg, phase_features

    chunk = sample["input"]["chunk"]
    state = EmgProcessState()
    proc = process_emg(
        EmgChunk(
            samples_uv=chunk["samples_uv"], start_ms=chunk["start_ms"], seq=chunk["seq"],
            session_id=chunk["session_id"], source_id=chunk["source_id"],
            clock_segment=chunk["clock_segment"], message_id=chunk["message_id"],
        ),
        state,
    )
    assert proc.disposition == "accepted"
    assert sum(proc.warm) == 125
    reproduced = phase_features(state.snapshot(), sample["input"]["phase"], sample["input"]["quality"])
    assert reproduced.to_dict() == result


def test_a10_whole_session_sample_reproduces_from_its_inputs():
    sample = json.loads(
        (ROOT / "experiments" / "A07" / "samples" / "a10_whole_session_feature_sample.v1.json").read_text(encoding="utf-8")
    )
    provider = whole_session_features(sample["input"]["rep"], sample["input"]["signals"])
    assert provider == sample["provider_output"]
    assert provider["feature_scope"] == "whole_session"
    assert provider["feature_version"] == "2.0.0+welch-v04"
    assert len(provider["values"]) == 14
    assert provider["values"][0] == pytest.approx(14.142135623730946)
    assert provider["values"][1] == pytest.approx(79.98651575314055, abs=1e-9)
