from __future__ import annotations

import inspect
import json
from pathlib import Path

import smartmuscle.emg_quality as q
from smartmuscle.emg_quality.models import _sha256_json

E = Path(__file__).resolve().parents[3]


def test_frozen_public_entry_signatures_and_exports():
    assert list(inspect.signature(q.screen_stream).parameters) == ["chunk", "state"]
    assert list(inspect.signature(q.assess_rep).parameters) == ["raw", "rep", "model"]
    assert list(inspect.signature(q.fit_quality).parameters) == ["fold", "feature_set"]
    assert list(inspect.signature(q.assess_auto_rep).parameters) == ["raw", "auto_segment", "model"]
    assert q.__version__ == "A05-B3-R1"
    assert q.__contract_version__ == "1.0.0"
    assert q.extract_features is q.extract_given_segment_features
    for name in ("screen_stream", "assess_rep", "fit_quality", "assess_auto_rep", "reassess_auto_rep"):
        assert name in q.__all__


def test_versioned_config_files_exactly_match_code_parameters_and_hash():
    base = json.loads((E / "configs/A05/baseline.v1.json").read_text(encoding="utf-8"))
    causal = json.loads((E / "configs/A05/causal.v1.json").read_text(encoding="utf-8"))
    assert base["parameters"] == q.BASELINE_PARAMS
    assert causal["parameters"] == q.CAUSAL_PARAMS
    assert base["parameters_sha256"] == _sha256_json(q.BASELINE_PARAMS) == q.CONFIG_SHA256
    assert causal["parameters_sha256"] == _sha256_json(q.CAUSAL_PARAMS)
    assert base["validation_status"] == "historical_reproduction_parameters"
    assert causal["validation_status"] == "unvalidated_heuristic_proposal"
    # These are explicitly different evidence levels; the causal proposal
    # never inherits the offline AP.
    assert causal["parameters"]["validation_status"] == "unvalidated_heuristic_not_an_AP_or_probability"
    assert causal["parameters"]["suspect_z"] == 4.0
    assert causal["parameters"]["recovery_windows"] == 2
    assert q.FEATURE_NAMES_9[:2] == ("peak_abs", "rms")
    assert q.FEATURE_NAMES_9[:6] == (
        "peak_abs", "rms", "crest_factor", "low_ratio_max", "low_ratio_median",
        "low_ratio_max_minus_median",
    )
    assert q.FEATURE_SETS == (2, 6, 9)
    assert q.FEATURE_UNITS_9 == ("uV", "uV", "1", "1", "1", "1", "m/s^2", "ADC", "ADC")
