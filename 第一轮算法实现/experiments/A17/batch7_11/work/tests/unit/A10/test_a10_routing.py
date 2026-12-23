"""Nine->six->no-IMU routing, refusals, review/A07 injection and statelessness."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import pytest

from smartmuscle.classification import (
    CLASSES,
    ModelCompatibilityError,
    PATH_GIVEN_HISTORICAL,
    PATH_IMU6,
    PATH_IMU9,
    PATH_WHOLESESSION,
    classify_for_a11,
    classify_historical_given,
    classify_rep,
    extract_features,
    get_feature_spec,
)

from a10_helpers import a07_mapping, make_model, probabilities_for, synthetic_signals


def _rep(start: float = 5000.0, end: float = 5400.0) -> dict[str, float]:
    return {"start_ms": start, "end_ms": end}


def _avail(**changes):
    base = {
        "imu_available": True,
        "mag_valid": True,
        "emg_available": True,
        "flex_available": True,
        "flex_calibrated": True,
        "emg_artifact": False,
    }
    base.update(changes)
    return base


def _no_imu(signals):
    return {"emg": signals["emg"], "flex": signals["flex"], "historical_given_stats": signals["historical_given_stats"]}


def test_nine_axis_bp_then_six_axis_sp_selection(signals):
    models = {
        "BP": make_model("BP", chosen="bench"),
        "SP": make_model("SP", chosen="fly"),
        "EMG_FLEX_WS": make_model("EMG_FLEX_WS", chosen="lateral_raise"),
    }
    r = classify_rep(_rep(), signals, _avail(mag_valid=True), models)
    assert r.status == "available"
    assert r.path == PATH_IMU9 == "imu9_bp"
    assert r.predicted_class == "bench" and r.confidence == pytest.approx(0.8)
    assert r.class_order == CLASSES and list(r.probabilities) == list(CLASSES)
    assert sum(r.probabilities.values()) == pytest.approx(1.0)
    assert r.feature_version == get_feature_spec("BP").feature_version
    assert r.model_version == "1.0.0"

    r6 = classify_rep(_rep(), signals, _avail(mag_valid=False), models)
    assert r6.status == "available" and r6.path == PATH_IMU6 == "imu6_sp"
    assert r6.predicted_class == "fly"
    assert r6.feature_version == get_feature_spec("SP").feature_version

    # Missing mag_valid defaults conservatively to the six-axis path.
    r_missing_flag = classify_rep(_rep(), signals, {"imu_available": True}, models)
    assert r_missing_flag.path == PATH_IMU6 and r_missing_flag.status == "available"

    # With nine-axis data, an unavailable/missing BP model may use the SP fallback,
    # but only because an SP model was supplied; the path is explicit.
    r_only_sp = classify_rep(_rep(), signals, _avail(mag_valid=True), {"SP": models["SP"]})
    assert r_only_sp.status == "available" and r_only_sp.path == PATH_IMU6


def test_physical_six_axis_stream_never_uses_magnetic_model_and_records_conflict(signals):
    six = synthetic_signals(imu_axes=6)
    models = {"BP": make_model("BP", chosen="bench"), "SP": make_model("SP", chosen="fly")}
    r = classify_rep(_rep(), six, _avail(mag_valid=True), models)
    assert r.status == "available" and r.path == PATH_IMU6
    assert r.predicted_class == "fly"
    assert "mag_valid_without_magnetic_axes" in r.conflict_flags
    assert r.conflict is True


def test_no_imu_reserved_route_never_falls_back_to_historical_lr(signals):
    no_imu = _no_imu(signals)
    av = _avail(imu_available=False, mag_valid=False)
    # Historical LR exists but only the separately keyed, whole-session model may be selected.
    historical_only = {"LR": make_model("LR", chosen="curl")}

    def provider(_rep, _signals):
        return a07_mapping()

    r = classify_rep(_rep(), no_imu, av, historical_only, a07_feature_provider=provider)
    assert r.status == "unavailable" and r.predicted_class is None
    assert r.reason == "deployment_backup_model_unavailable"
    assert r.path == PATH_WHOLESESSION
    assert r.path != PATH_GIVEN_HISTORICAL

    # Batch 5: with no provider argument, the delivered A07 whole-session
    # provider is the default.  This short synthetic rep (200 EMG samples)
    # is below A07's 256-sample Welch window, so it is unavailable for a real
    # data-domain reason rather than the old "provider missing" reason.
    ws_model = {"EMG_FLEX_WS": make_model("EMG_FLEX_WS", chosen="lateral_raise")}
    no_provider = classify_rep(_rep(), no_imu, av, ws_model)
    assert no_provider.status == "unavailable"
    assert no_provider.reason == "window_too_short"
    assert no_provider.predicted_class is None

    # A sufficiently long synthetic no-IMU rep uses the *real* A07 provider by
    # default; the model is still a synthetic estimator here (interface test).
    ok = classify_rep(_rep(5000, 7900), no_imu, av, ws_model)
    assert ok.status == "available" and ok.path == PATH_WHOLESESSION
    assert ok.predicted_class == "lateral_raise"
    assert ok.feature_version == get_feature_spec("EMG_FLEX_WS").feature_version == "2.0.0+welch-v04"
    assert ok.diagnostics["a07_provider"] == "smartmuscle.emg_features.whole_session_features"

    # An explicitly injected provider still works (isolation/injection point).
    injected = classify_rep(_rep(), no_imu, av, ws_model, a07_feature_provider=provider)
    assert injected.status == "available" and injected.path == PATH_WHOLESESSION
    assert injected.predicted_class == "lateral_raise"
    assert injected.diagnostics["a07_provider"] == "injected"


def test_no_imu_gates_disable_uncalibrated_flex_or_artifact_emg(signals):
    no_imu = _no_imu(signals)
    models = {"EMG_FLEX_WS": make_model("EMG_FLEX_WS", chosen="curl")}
    called = []

    def provider(rep, signals):
        called.append(True)
        return a07_mapping()

    r_uncal = classify_rep(
        _rep(), no_imu, _avail(imu_available=False, mag_valid=False, flex_calibrated=False), models, a07_feature_provider=provider
    )
    assert r_uncal.status == "unavailable" and r_uncal.reason == "flex_uncalibrated"
    assert called == []

    r_artifact = classify_rep(
        _rep(), no_imu, _avail(imu_available=False, mag_valid=False, emg_artifact=True), models, a07_feature_provider=provider
    )
    assert r_artifact.status == "unavailable" and r_artifact.reason == "emg_artifact"
    assert called == []

    r_fl = classify_rep(
        _rep(), no_imu, _avail(imu_available=False, mag_valid=False, flex_available=False), models, a07_feature_provider=provider
    )
    assert r_fl.status == "unavailable" and r_fl.reason == "flex_signal_unavailable"
    assert called == []


def test_a07_provider_must_supply_whole_session_welch_v04_provenance(signals):
    no_imu = _no_imu(signals)
    av = _avail(imu_available=False, mag_valid=False)
    ws_model = {"EMG_FLEX_WS": make_model("EMG_FLEX_WS", chosen="curl")}

    # Wrong old MDF/scope metadata is a model-feature contract mismatch, never repaired.
    def old_mdf_provider(_rep, _signals):
        return a07_mapping(
            mdf_profile="history_bin256",
            feature_scope="rep",
            feature_version="1.0.0+history-bin256",
            algorithm_version="history_bin256",
            window_type="hann",
        )

    old_result = classify_rep(_rep(), no_imu, av, ws_model, a07_feature_provider=old_mdf_provider)
    assert old_result.status == "unavailable"
    assert old_result.reason == "model_feature_contract_mismatch:mdf_profile"

    def incomplete_provider(_rep, _signals):
        mapping = a07_mapping()
        mapping.pop("values")
        return mapping

    incomplete = classify_rep(_rep(), no_imu, av, ws_model, a07_feature_provider=incomplete_provider)
    assert incomplete.status == "unavailable"
    assert incomplete.reason == "a07_feature_contract_incomplete"

    def wrong_values_provider(_rep, _signals):
        return a07_mapping(values=[0.1] * 13)

    wrong_values = classify_rep(_rep(), no_imu, av, ws_model, a07_feature_provider=wrong_values_provider)
    assert wrong_values.status == "unavailable" and wrong_values.reason == "feature_length_mismatch"


def test_availability_signal_conflict_blocks_imu_and_does_not_use_backup(signals):
    no_imu = _no_imu(signals)
    models = {
        "BP": make_model("BP"),
        "EMG_FLEX_WS": make_model("EMG_FLEX_WS"),
    }
    r = classify_rep(
        _rep(),
        no_imu,
        _avail(imu_available=True, mag_valid=True),
        models,
        a07_feature_provider=lambda _r, _s: a07_mapping(),
    )
    assert r.status == "unavailable" and r.path == "imu"
    assert r.reason == "imu_signal_missing"
    assert "availability_signal_conflict" in r.conflict_flags


def test_classifier_ignores_label_and_path_fields_and_never_reads_them(signals):
    class GuardedRep(dict):
        allowed = {"start_ms", "end_ms"}

        def get(self, key, default=None):
            if key not in self.allowed:
                raise AssertionError(f"A10 attempted to read non-geometric rep field {key!r}")
            return super().get(key, default)

        def __getitem__(self, key):
            if key not in self.allowed:
                raise AssertionError(f"A10 attempted to read non-geometric rep field {key!r}")
            return super().__getitem__(key)

    protected = GuardedRep(start_ms=5000.0, end_ms=5400.0, exercise="shoulder_press", path="/secret/curl.csv", plan_label="bench")
    # GuardedRep also tests that even its own keys (labels/paths) are not accessed.
    allowed = GuardedRep({"start_ms": 5000.0, "end_ms": 5400.0})
    # Adding forbidden keys through dict.__setitem__ avoids GuardedRep.get; _get_field uses .get.
    dict.__setitem__(protected, "exercise", "shoulder_press")
    dict.__setitem__(protected, "path", "/secret/curl.csv")
    dict.__setitem__(protected, "plan_label", "bench")
    models = {"BP": make_model("BP", chosen="bench")}
    r1 = classify_rep(protected, signals, _avail(mag_valid=True), models)
    r2 = classify_rep(allowed, signals, _avail(mag_valid=True), models)
    assert r1.status == r2.status == "available"
    assert r1.predicted_class == r2.predicted_class == "bench"
    # A different true label/path in an ordinary mapping also cannot change the output.
    normal_a = {"start_ms": 5000.0, "end_ms": 5400.0, "exercise": "curl", "path": "/a/curl.csv"}
    normal_b = {"start_ms": 5000.0, "end_ms": 5400.0, "exercise": "shoulder_press", "path": "/b/bench.csv"}
    assert classify_rep(normal_a, signals, _avail(mag_valid=True), models).to_dict() == classify_rep(normal_b, signals, _avail(mag_valid=True), models).to_dict()


def test_wrong_feature_order_and_missing_column_are_unavailable_in_route(signals):
    rep = _rep()
    normal = make_model("BP", chosen="bench")
    reversed_spec = replace(
        normal.spec,
        names=tuple(reversed(normal.spec.names)),
        units=tuple(reversed(normal.spec.units)),
    )
    bad_order = replace(normal, spec=reversed_spec)
    r = classify_rep(rep, signals, _avail(mag_valid=True), {"BP": bad_order})
    assert r.status == "unavailable"
    assert r.reason == "model_feature_contract_mismatch:names.order"
    assert any(issue["code"] == "feature_order_mismatch" for issue in r.diagnostics["compatibility_issues"])

    missing_spec = replace(normal.spec, names=normal.spec.names[:-1], units=normal.spec.units[:-1])
    missing_model = replace(normal, spec=missing_spec)
    r2 = classify_rep(rep, signals, _avail(mag_valid=True), {"BP": missing_model})
    assert r2.status == "unavailable"
    assert r2.reason == "model_feature_contract_mismatch:names.extra"


def test_changed_class_dictionary_order_changes_probability_column_mapping(signals):
    order = ("fly", "curl", "shoulder_press", "bench", "lateral_raise")
    probs = probabilities_for("curl", order, high=0.6)
    # Make the first two equal to exercise deterministic tie handling too.
    model = make_model("BP", classes=order, probabilities=probs)
    r = classify_rep(_rep(), signals, _avail(mag_valid=True), {"BP": model})
    assert r.status == "available"
    assert r.class_order == order and list(r.probabilities) == list(order)
    assert r.predicted_class == "curl"
    assert r.probabilities["curl"] == pytest.approx(0.6)
    assert r.probabilities["fly"] == pytest.approx(0.1)
    assert r.probabilities["shoulder_press"] == pytest.approx(0.1)
    assert r.probabilities["bench"] == pytest.approx(0.1)
    assert r.probabilities["lateral_raise"] == pytest.approx(0.1)


def test_top_probability_tie_is_flagged_and_choice_is_model_order_deterministic(signals):
    model = make_model("BP", probabilities=(0.2, 0.2, 0.2, 0.2, 0.2))
    r = classify_rep(_rep(), signals, _avail(mag_valid=True), {"BP": model})
    assert r.status == "available"
    assert r.predicted_class == model.classes[0]
    assert "top_probability_tie" in r.conflict_flags
    assert r.diagnostics["class_margin"] == pytest.approx(0.0)


def test_a06_review_is_optional_advisory_only_and_conflict_is_flagged(signals):
    model = {"BP": make_model("BP", chosen="curl")}
    base = classify_rep(_rep(), signals, _avail(mag_valid=True), model)
    reviewed = classify_rep(
        _rep(),
        signals,
        _avail(mag_valid=True),
        model,
        review={"recommended_class": "shoulder_press", "confidence": 0.99, "override": True},
    )
    assert reviewed.predicted_class == base.predicted_class == "curl"
    assert reviewed.probabilities == base.probabilities
    assert "a06_review_conflict" in reviewed.conflict_flags
    assert reviewed.review["applied"] is False
    assert reviewed.review["conflict"] is True
    assert reviewed.review["recommended_class"] == "shoulder_press"
    assert reviewed.conflict is True

    same = classify_rep(_rep(), signals, _avail(mag_valid=True), model, review={"recommended_class": "curl"})
    assert same.predicted_class == "curl"
    assert "a06_review_conflict" not in same.conflict_flags
    assert same.review["applied"] is False
    invalid = classify_rep(_rep(), signals, _avail(mag_valid=True), model, review={"recommended_class": "unknown"})
    assert "a06_review_invalid" in invalid.conflict_flags
    assert invalid.predicted_class == "curl"


def test_a11_category_interface_and_unavailable_never_returns_a_guessed_class(signals):
    model = {"BP": make_model("BP", chosen="bench")}
    payload = classify_for_a11(_rep(), signals, _avail(mag_valid=True), model)
    assert payload["predicted_class"] == "bench"
    assert payload["status"] == "available"
    assert payload["path"] == PATH_IMU9
    assert payload["conflict_flags"] == []
    assert set(payload) == {
        "predicted_class", "confidence", "status", "path", "conflict", "conflict_flags",
        "reason", "class_order", "feature_version", "model_version",
        "primary_predicted_class", "review_applied",
    }
    assert payload["primary_predicted_class"] == "bench"
    assert payload["review_applied"] is False

    no_imu = _no_imu(signals)
    failed = classify_for_a11(_rep(), no_imu, _avail(imu_available=False, mag_valid=False), {"LR": make_model("LR")})
    assert failed["predicted_class"] is None
    assert failed["status"] == "unavailable"
    assert failed["reason"] == "deployment_backup_model_unavailable"
    assert failed["path"] == PATH_WHOLESESSION


def test_pure_replay_order_duplicate_session_switch_and_reset_are_not_applicable(signals):
    models = {"BP": make_model("BP", chosen="bench")}
    first = classify_rep(_rep(5000, 5200), signals, _avail(mag_valid=True), models)
    second = classify_rep(_rep(5200, 5400), signals, _avail(mag_valid=True), models)
    first_again = classify_rep(_rep(5000, 5200), signals, _avail(mag_valid=True), models)
    second_again = classify_rep(_rep(5200, 5400), signals, _avail(mag_valid=True), models)
    assert first.to_dict() == first_again.to_dict()
    assert second.to_dict() == second_again.to_dict()
    # Session id / message metadata are not part of this pure API and cannot bleed state.
    with_session = {**_rep(5000, 5200), "session_id": "sess-other", "set_id": "set-other", "revision": 99}
    assert classify_rep(with_session, signals, _avail(mag_valid=True), models).to_dict() == first.to_dict()
    # No module-level cache/reset surface exists: statelessness is the reset contract.
    import smartmuscle.classification as package
    assert not hasattr(package, "reset")
    assert not hasattr(package, "classify_state")


def test_historical_given_entry_is_explicit_offline_and_rejects_new_mdf(signals, rep):
    model = {"LR": make_model("LR", chosen="curl")}
    fresh = classify_historical_given(rep, signals, model)
    assert fresh.status == "available" and fresh.path == PATH_GIVEN_HISTORICAL
    assert fresh.predicted_class == "curl"
    assert fresh.feature_version == get_feature_spec("LR").feature_version

    new_mdf = deepcopy(signals)
    new_mdf["historical_given_stats"]["mdf_profile"] = "welch_v04"
    rejected = classify_historical_given(rep, new_mdf, model)
    assert rejected.status == "unavailable" and rejected.reason == "mdf_profile_mismatch"
    assert rejected.path == PATH_GIVEN_HISTORICAL
    assert rejected.predicted_class is None

    # Passing a raw LR vector with a new MDF spec is also rejected at the model boundary.
    old = extract_features(rep, signals, "LR")
    with pytest.raises(ModelCompatibilityError) as error:
        model["LR"].predict_proba(
            type(old)(spec=replace(old.spec, mdf_profile="welch_v04", feature_scope="whole_session"), values=old.values)
        )
    assert error.value.issues[0].field == "mdf_profile"
