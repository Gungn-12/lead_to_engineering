"""Build the A01 contract fixtures deterministically.

Run from E:
    python3 -B experiments/A01/build_fixtures.py

These are synthetic contract examples only.  They are not real training data
and are never fed to a signal algorithm.
"""

# ruff: noqa: E402

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(E))

from smartmuscle.core import CONTRACT_VERSION


VALID = E / "tests" / "fixtures" / "contracts" / "valid"
INVALID = E / "tests" / "fixtures" / "contracts" / "invalid"

BIG_US = "9007199254740993"  # 2**53 + 1: must stay a decimal string in JS


def rec(record_type: str, identifier: str, revision: int = 1, **fields):
    result = {
        "schema_version": CONTRACT_VERSION,
        "record_type": record_type,
        "id": identifier,
        "revision": revision,
    }
    result.update(fields)
    return result


def base_bundle():
    records = []
    records.append(
        rec(
            "exercise",
            "ex-bench",
            action_class="bench",
            label="卧推",
            description="动作定义，不含任何计划边界或观测结论。",
        )
    )
    records.append(
        rec(
            "variant",
            "var-bench-flat",
            exercise_id="ex-bench",
            label="平板杠铃卧推",
        )
    )
    records.append(
        rec(
            "user_goal",
            "goal-demo-1",
            subject_id="subject-demo",
            metric_key="completed_repetitions",
            unit="rep",
            comparator="gte",
            target_value=2,
            started_at_ms=0,
            ended_at_ms=30000,
            status="achieved",
            notes="用户目标单独记录，不覆盖观测值。",
        )
    )
    records.append(
        rec(
            "session",
            "sess-demo",
            subject_id="subject-demo",
            label="合成契约样例场次",
            started_at_ms=0,
            ended_at_ms=60000,
            status="completed",
        )
    )
    records.append(
        rec(
            "set",
            "set-demo-1",
            session_id="sess-demo",
            exercise_id="ex-bench",
            variant_id="var-bench-flat",
            started_at_ms=1000,
            ended_at_ms=30000,
            status="completed",
            plan_label="planned-8",
            plan={
                "planned_repetitions": 8,
                "planned_load_kg": 40,
                "target_rom_deg": 90,
                "planned_rest_ms": 120000,
            },
            goal_ids=["goal-demo-1"],
        )
    )
    records.extend(
        [
            rec("device", "dev-emg-1", kind="emg_node", label="合成左臂肌电节点", model="synthetic"),
            rec("device", "dev-imu-1", kind="imu", label="合成腕部 IMU", model="synthetic"),
            rec("device", "dev-camera-1", kind="camera", label="合成侧拍相机", model="synthetic"),
            rec("device", "dev-scale-1", kind="scale", label="合成体重/支撑设备", model="synthetic"),
        ]
    )
    records.extend(
        [
            rec(
                "binding_segment",
                "bind-emg-1",
                device_id="dev-emg-1",
                session_id="sess-demo",
                subject_id="subject-demo",
                body_site="upper_arm",
                side="left",
                placement_orientation="anterior_long_axis_proximal",
                started_at_ms=0,
                ended_at_ms=60000,
                calibration_id="cal-emg-1",
            ),
            rec(
                "binding_segment",
                "bind-imu-1",
                device_id="dev-imu-1",
                session_id="sess-demo",
                subject_id="subject-demo",
                body_site="wrist",
                side="left",
                placement_orientation="dorsal_arm_distal",
                started_at_ms=0,
                ended_at_ms=60000,
                calibration_id=None,
            ),
            rec(
                "binding_segment",
                "bind-camera-1",
                device_id="dev-camera-1",
                session_id="sess-demo",
                subject_id="subject-demo",
                body_site="environment",
                side="not_applicable",
                placement_orientation="left_side_view",
                started_at_ms=0,
                ended_at_ms=60000,
                calibration_id=None,
            ),
        ]
    )
    # First clock segment ends at 30 s; a new segment begins at that boundary.
    records.extend(
        [
            rec(
                "clock_segment",
                "clock-emg-1",
                source_ids=["dev-emg-1"],
                event_time_ms=0,
                available_at_ms=5,
                revision_time_ms=10,
                session_id="sess-demo",
                device_id="dev-emg-1",
                sequence=0,
                device_time_origin_us=BIG_US,
                session_time_origin_ms=0.0,
                rate=1.0,
                residual_bound_ms=0.5,
                valid_from_ms=0,
                valid_to_ms=30000,
                method="affine",
            ),
            rec(
                "clock_segment",
                "clock-emg-2",
                source_ids=["dev-emg-1", "clock-emg-1"],
                event_time_ms=30000,
                available_at_ms=30010,
                revision_time_ms=30020,
                session_id="sess-demo",
                device_id="dev-emg-1",
                sequence=1,
                device_time_origin_us="9007199254741000",
                session_time_origin_ms=30000.0,
                rate=1.0,
                residual_bound_ms=1.0,
                valid_from_ms=30000,
                valid_to_ms=60000,
                supersedes_clock_segment_id="clock-emg-1",
                method="affine",
            ),
            rec(
                "clock_segment",
                "clock-imu-1",
                source_ids=["dev-imu-1"],
                event_time_ms=0,
                available_at_ms=5,
                revision_time_ms=10,
                session_id="sess-demo",
                device_id="dev-imu-1",
                sequence=0,
                device_time_origin_us=BIG_US,
                session_time_origin_ms=0.0,
                rate=1.0,
                residual_bound_ms=1.0,
                valid_from_ms=0,
                valid_to_ms=60000,
                method="affine",
            ),
            rec(
                "clock_segment",
                "clock-camera-1",
                source_ids=["dev-camera-1"],
                event_time_ms=0,
                available_at_ms=10,
                revision_time_ms=20,
                session_id="sess-demo",
                device_id="dev-camera-1",
                sequence=0,
                device_time_origin_us=BIG_US,
                session_time_origin_ms=0.0,
                rate=1.0,
                residual_bound_ms=5.0,
                valid_from_ms=0,
                valid_to_ms=60000,
                method="affine",
            ),
        ]
    )
    records.append(
        rec(
            "calibration",
            "cal-emg-1",
            source_ids=["dev-emg-1", "bind-emg-1", "sess-demo"],
            event_time_ms=0,
            available_at_ms=10,
            revision_time_ms=15,
            device_id="dev-emg-1",
            binding_segment_id="bind-emg-1",
            session_id="sess-demo",
            calibration_version="1.0.0",
            method="synthetic_rest_baseline",
            parameters={"rest_mean_uV": 0.2},
            valid_from_ms=0,
            valid_to_ms=30000,
            status="valid",
        )
    )
    records.extend(
        [
            rec(
                "signal_stream",
                "stream-emg-1",
                device_id="dev-emg-1",
                binding_segment_id="bind-emg-1",
                session_id="sess-demo",
                clock_segment_id="clock-emg-1",
                channel="emg_raw",
                modality="emg",
                unit="uV",
                sample_rate_hz=500.0,
                grid_origin_device_us=BIG_US,
            ),
            rec(
                "signal_stream",
                "stream-imu-1",
                device_id="dev-imu-1",
                binding_segment_id="bind-imu-1",
                session_id="sess-demo",
                clock_segment_id="clock-imu-1",
                channel="acc_x",
                modality="imu",
                unit="m/s^2",
                sample_rate_hz=100.0,
                grid_origin_device_us=BIG_US,
            ),
            rec(
                "signal_stream",
                "stream-video-1",
                device_id="dev-camera-1",
                binding_segment_id="bind-camera-1",
                session_id="sess-demo",
                clock_segment_id="clock-camera-1",
                channel="rgb",
                modality="video",
                unit="frame",
                sample_rate_hz=30.0,
                grid_origin_device_us=BIG_US,
            ),
        ]
    )
    records.extend(
        [
            rec(
                "signal_slice",
                "slice-emg-1",
                stream_id="stream-emg-1",
                clock_segment_id="clock-emg-1",
                continuity_id="cont-emg-1",
                start_sample_index=0,
                end_sample_index=250,
                start_ms=0.0,
                end_ms=500.0,
                available_at_ms=510.0,
                revision_time_ms=515.0,
            ),
            rec(
                "coverage_boundary",
                "cov-emg-1",
                source_ids=["stream-emg-1"],
                stream_id="stream-emg-1",
                clock_segment_id="clock-emg-1",
                continuity_id="cont-emg-1",
                first_sample_index=0,
                sample_count=250,
                coverage_right_ms=500.0,
                available_at_ms=510.0,
                revision_time_ms=515.0,
            ),
            rec(
                "coverage_boundary",
                "cov-imu-1",
                source_ids=["stream-imu-1"],
                stream_id="stream-imu-1",
                clock_segment_id="clock-imu-1",
                continuity_id="cont-imu-1",
                first_sample_index=0,
                sample_count=50,
                coverage_right_ms=500.0,
                available_at_ms=505.0,
                revision_time_ms=508.0,
            ),
            rec(
                "watermark",
                "wm-path-base-1",
                source_ids=["cov-emg-1", "cov-imu-1"],
                session_id="sess-demo",
                path_id="activity_main",
                required_stream_ids=["stream-emg-1", "stream-imu-1"],
                coverage_ids=["cov-emg-1", "cov-imu-1"],
                watermark_ms=500.0,
                available_at_ms=510.0,
                revision_time_ms=515.0,
                note="min(500,500) over required channels; not the 498 ms last-sample time.",
            ),
            rec(
                "gap",
                "gap-emg-1",
                source_ids=["stream-emg-1"],
                event_time_ms=510.0,
                available_at_ms=520.0,
                revision_time_ms=530.0,
                stream_id="stream-emg-1",
                clock_segment_id="clock-emg-1",
                continuity_id="cont-emg-1",
                start_ms=500.0,
                end_ms=750.0,
                start_sample_index=250,
                end_sample_index=375,
                reason="packet_loss",
                confirmed=True,
            ),
        ]
    )
    records.append(
        rec(
            "evidence",
            "ev-base-1",
            source_ids=["stream-emg-1"],
            event_time_ms=2300.0,
            available_at_ms=2400.0,
            revision_time_ms=2500.0,
            kind="emg_repetition_evidence",
            subject_ids=["stream-emg-1"],
            interval={"start_ms": 2400.0, "end_ms": 4300.0},
            quality=0.95,
            status="available",
            payload={"threshold_exceeded": True, "synthetic": True},
        )
    )
    records.append(
        rec(
            "candidate",
            "cand-base-1",
            source_ids=["ev-base-1"],
            event_time_ms=4300.0,
            available_at_ms=4350.0,
            revision_time_ms=4400.0,
            kind="repetition",
            side="left",
            source_path="emg_main",
            start_ms=2400.0,
            end_ms=4300.0,
            score=0.95,
            status="confirmed",
            countable=False,
            evidence_ids=["ev-base-1"],
        )
    )
    records.extend(
        [
            rec(
                "repetition",
                "rep-1",
                source_ids=["cand-base-1"],
                event_time_ms=4200.0,
                available_at_ms=4500.0,
                revision_time_ms=4550.0,
                set_id="set-demo-1",
                ordinal=1,
                start_ms=2500.0,
                end_ms=4200.0,
                side="left",
                status="confirmed",
                countable=True,
            ),
            rec(
                "repetition",
                "rep-2",
                source_ids=["stream-emg-1"],
                event_time_ms=7000.0,
                available_at_ms=7100.0,
                revision_time_ms=7150.0,
                set_id="set-demo-1",
                ordinal=2,
                start_ms=5200.0,
                end_ms=7000.0,
                side="left",
                status="confirmed",
                countable=True,
            ),
            rec(
                "phase",
                "phase-conc-rep1",
                source_ids=["rep-1"],
                event_time_ms=3300.0,
                available_at_ms=3400.0,
                revision_time_ms=3500.0,
                rep_id="rep-1",
                phase_type="concentric",
                start_ms=2500.0,
                end_ms=3300.0,
                start_error_ms=15.0,
                end_error_ms=20.0,
                status="confirmed",
            ),
            rec(
                "phase",
                "phase-ecc-rep1-pending",
                source_ids=["rep-1"],
                event_time_ms=4200.0,
                available_at_ms=4500.0,
                revision_time_ms=4550.0,
                rep_id="rep-1",
                phase_type="eccentric",
                start_ms=3300.0,
                end_ms=4200.0,
                start_error_ms=25.0,
                end_error_ms=25.0,
                status="pending",
                reason="waiting_for_turnaround_confirmation",
            ),
            rec(
                "rest_interval",
                "rest-rep1-rep2",
                source_ids=["rep-1", "rep-2"],
                event_time_ms=5200.0,
                available_at_ms=5250.0,
                revision_time_ms=5260.0,
                after_rep_id="rep-1",
                before_rep_id="rep-2",
                start_ms=4200.0,
                end_ms=5200.0,
                start_error_ms=20.0,
                end_error_ms=20.0,
                status="confirmed",
            ),
        ]
    )
    records.extend(
        [
            rec(
                "metric",
                "metric-mdf-rep1",
                source_ids=["stream-emg-1"],
                event_time_ms=4500.0,
                available_at_ms=4700.0,
                revision_time_ms=4800.0,
                metric_key="mdf_hz",
                value=None,
                unit="Hz",
                quality=0.0,
                status="unavailable",
                reason="window_too_short",
                scope={"session_id": "sess-demo", "set_id": "set-demo-1", "rep_id": "rep-1"},
                version="welch_v04",
            ),
            rec(
                "metric",
                "metric-count-set",
                source_ids=["rep-1", "rep-2"],
                event_time_ms=7000.0,
                available_at_ms=7200.0,
                revision_time_ms=7250.0,
                metric_key="completed_repetitions",
                value=2,
                unit="rep",
                quality=1.0,
                status="available",
                scope={"session_id": "sess-demo", "set_id": "set-demo-1"},
                coverage=1.0,
                version="v1",
            ),
            rec(
                "metric",
                "metric-zero-rep1",
                source_ids=["rep-1"],
                event_time_ms=4500.0,
                available_at_ms=4700.0,
                revision_time_ms=4800.0,
                metric_key="velocity_loss_pct",
                value=0,
                unit="%",
                quality=1.0,
                status="available",
                scope={"rep_id": "rep-1"},
                version="v1",
            ),
        ]
    )
    records.extend(
        [
            rec(
                "quality_flag",
                "qf-emg-low-snr-1",
                source_ids=["metric-mdf-rep1"],
                event_time_ms=4800.0,
                available_at_ms=4900.0,
                revision_time_ms=5000.0,
                code="low_snr",
                severity="warning",
                status="active",
                quality=0.3,
                reason="synthetic quality warning",
                affected_ids=["metric-mdf-rep1"],
                metric_keys=["mdf_hz"],
            ),
            rec(
                "capability",
                "cap-main-binding-1",
                source_ids=["bind-emg-1"],
                event_time_ms=1000.0,
                available_at_ms=1100.0,
                revision_time_ms=1200.0,
                capability="activity_main",
                task="activity_detection",
                target_type="binding_segment",
                target_id="bind-emg-1",
                status="supported",
                modalities=["emg", "imu"],
                body_sites=["upper_arm", "wrist"],
                sides=["left"],
                valid_from_ms=1000.0,
                valid_to_ms=50000.0,
                min_quality=0.5,
                requirements={"required_modalities": ["emg", "imu"], "synthetic": True},
            ),
            rec(
                "reference_snapshot",
                "ref-snapshot-1",
                source_ids=["metric-count-set", "metric-mdf-rep1"],
                event_time_ms=8000.0,
                available_at_ms=8100.0,
                revision_time_ms=8200.0,
                subject_id="subject-demo",
                context_key="bench/flat/left-upper-arm",
                as_of_ms=4800.0,
                snapshot_version="1.0.0",
                entries=[
                    {
                        "metric_key": "completed_repetitions",
                        "value": 2,
                        "unit": "rep",
                        "quality": 1.0,
                        "status": "available",
                        "source_ids": ["metric-count-set"],
                        "version": "v1",
                    },
                    {
                        "metric_key": "mdf_hz",
                        "value": None,
                        "unit": "Hz",
                        "quality": 0.0,
                        "status": "unavailable",
                        "reason": "window_too_short",
                        "source_ids": ["metric-mdf-rep1"],
                        "version": "welch_v04",
                    },
                ],
            ),
            rec(
                "feedback",
                "feedback-1",
                source_ids=["ev-base-1"],
                event_time_ms=8300.0,
                available_at_ms=8320.0,
                revision_time_ms=8340.0,
                feedback_key="tempo_prompt_v1",
                message="保持匀速动作",
                channel="app",
                status="issued",
                priority=1,
                rep_id="rep-1",
                reference_snapshot_id="ref-snapshot-1",
                basis_evidence_ids=["ev-base-1"],
            ),
            rec(
                "revision_event",
                "rev-ev-rep1-create",
                source_ids=["rep-1"],
                event_time_ms=4500.0,
                available_at_ms=4550.0,
                revision_time_ms=4560.0,
                target_id="rep-1",
                target_record_type="repetition",
                from_revision=0,
                to_revision=1,
                change_kind="created",
                reason="synthetic creation audit",
            ),
            rec(
                "prediction",
                "pred-quality-rep1",
                source_ids=["ev-base-1"],
                event_time_ms=4500.0,
                available_at_ms=4700.0,
                revision_time_ms=4800.0,
                target_type="rep",
                target_id="rep-1",
                prediction_key="quality_risk",
                value=0.2,
                unit="1",
                confidence=0.7,
                status="available",
                model_manifest_id="manifest-welch-v04",
                model_version="1.0.0",
                feature_version="1.0.0",
            ),
            rec(
                "model_manifest",
                "manifest-welch-v04",
                model_id="fallback_emg_14d",
                model_version="1.0.0",
                model_kind="repetition_classifier",
                runtime="shared",
                feature_id="emg_stats_14d",
                feature_version="1.0.0",
                feature_scope="whole_session",
                mdf_profile="welch_v04",
                branch="raw",
                sampling_rate_hz=500.0,
                window_type="hann_periodic",
                window_samples=256,
                overlap_samples=128,
                band_hz=[20, 210],
                algorithm_version="welch_v04",
                output_classes=["bench", "curl", "fly", "lateral_raise", "shoulder_press"],
                notes="Synthetic contract manifest; no weights are shipped by A01.",
            ),
        ]
    )
    return records


def split_bundle():
    parent = rec(
        "repetition",
        "rep-long-1",
        source_ids=["stream-emg-1"],
        event_time_ms=16000.0,
        available_at_ms=16100.0,
        revision_time_ms=16200.0,
        set_id="set-demo-1",
        ordinal=3,
        start_ms=10000.0,
        end_ms=16000.0,
        side="left",
        status="superseded",
        countable=False,
        replaced_by=["rep-split-a", "rep-split-b"],
        reason="initial long segment replaced by two confirmed repetitions",
    )
    child_a = rec(
        "repetition",
        "rep-split-a",
        source_ids=["stream-emg-1"],
        event_time_ms=12700.0,
        available_at_ms=16400.0,
        revision_time_ms=16500.0,
        set_id="set-demo-1",
        ordinal=4,
        start_ms=10000.0,
        end_ms=12700.0,
        side="left",
        status="confirmed",
        countable=True,
        supersedes=["rep-long-1"],
    )
    child_b = rec(
        "repetition",
        "rep-split-b",
        source_ids=["stream-emg-1"],
        event_time_ms=16000.0,
        available_at_ms=16400.0,
        revision_time_ms=16500.0,
        set_id="set-demo-1",
        ordinal=5,
        start_ms=13200.0,
        end_ms=16000.0,
        side="left",
        status="confirmed",
        countable=True,
        supersedes=["rep-long-1"],
    )
    return [parent, child_a, child_b]


def bilateral_bundle():
    left = rec(
        "repetition",
        "rep-bil-left",
        source_ids=["stream-emg-1"],
        event_time_ms=19500.0,
        available_at_ms=19600.0,
        revision_time_ms=19700.0,
        set_id="set-demo-1",
        ordinal=6,
        start_ms=18000.0,
        end_ms=19500.0,
        side="left",
        status="confirmed",
        countable=True,
    )
    right = rec(
        "repetition",
        "rep-bil-right",
        source_ids=["stream-emg-1"],
        event_time_ms=19600.0,
        available_at_ms=19600.0,
        revision_time_ms=19700.0,
        set_id="set-demo-1",
        ordinal=7,
        start_ms=18050.0,
        end_ms=19600.0,
        side="right",
        status="confirmed",
        countable=True,
    )
    group = rec(
        "bilateral_group",
        "bil-group-1",
        source_ids=["rep-bil-left", "rep-bil-right"],
        event_time_ms=19600.0,
        available_at_ms=19650.0,
        revision_time_ms=19700.0,
        group_event_id="bg-1",
        role="bilateral_parent",
        member_ids=["rep-bil-left", "rep-bil-right"],
        member_roles={"rep-bil-left": "left", "rep-bil-right": "right"},
        start_ms=18000.0,
        end_ms=19600.0,
        status="confirmed",
        counts_as_single_event=True,
    )
    receipt = rec(
        "evidence",
        "ev-bilateral-receipt-1",
        source_ids=["bil-group-1"],
        event_time_ms=19600.0,
        available_at_ms=19700.0,
        revision_time_ms=19800.0,
        kind="bilateral_relation_receipt",
        subject_ids=["bil-group-1"],
        interval={"start_ms": 18000.0, "end_ms": 19600.0},
        quality=0.95,
        status="available",
        payload={
            "group_event_id": "bg-1",
            "role": "bilateral_parent",
            "member_ids": ["rep-bil-left", "rep-bil-right"],
            "member_roles": {"rep-bil-left": "left", "rep-bil-right": "right"},
        },
    )
    return [left, right, group, receipt]


def occlusion_bundle():
    return [
        rec(
            "evidence",
            "ev-visual-occluded-1",
            source_ids=["stream-video-1"],
            event_time_ms=12000.0,
            available_at_ms=12100.0,
            revision_time_ms=12200.0,
            kind="visual_candidate",
            interval={"start_ms": 10000.0, "end_ms": 12000.0},
            quality=0.0,
            status="unavailable",
            reason="visual_occluded",
            payload={"visible_frames": 0, "total_frames": 24},
        )
    ]


def independent_measurement_bundle():
    weight = rec(
        "measurement",
        "meas-weight-1",
        source_ids=["dev-scale-1"],
        event_time_ms=1200.0,
        available_at_ms=1300.0,
        revision_time_ms=1400.0,
        measurement_type="body_weight",
        subject_id="subject-demo",
        session_id="sess-demo",
        device_id="dev-scale-1",
        value=72.5,
        unit="kg",
        quality=1.0,
        status="available",
        version="v1",
    )
    weight_metric = rec(
        "metric",
        "metric-weight-1",
        source_ids=["meas-weight-1"],
        event_time_ms=1300.0,
        available_at_ms=1400.0,
        revision_time_ms=1500.0,
        metric_key="body_mass",
        value=72.5,
        unit="kg",
        quality=1.0,
        status="available",
        scope={"measurement_id": "meas-weight-1"},
        version="v1",
    )
    placeholder = rec(
        "measurement",
        "meas-support-placeholder-1",
        source_ids=["dev-scale-1"],
        event_time_ms=2000.0,
        available_at_ms=2100.0,
        revision_time_ms=2200.0,
        measurement_type="support_series_placeholder",
        subject_id="subject-demo",
        session_id="sess-demo",
        device_id="dev-scale-1",
        quality=0.0,
        status="unavailable",
        reason="scale_algorithm_not_in_a01_batch",
        version="v1",
    )
    window = rec(
        "support_window",
        "support-window-placeholder-1",
        source_ids=["meas-support-placeholder-1"],
        event_time_ms=3000.0,
        available_at_ms=3100.0,
        revision_time_ms=3200.0,
        session_id="sess-demo",
        start_ms=1000.0,
        end_ms=3000.0,
        measurement_ids=["meas-support-placeholder-1"],
        status="unavailable",
        quality=0.0,
        coverage=0.0,
        reason="scale_algorithm_not_in_a01_batch",
    )
    support_metric = rec(
        "metric",
        "metric-support-load-placeholder-1",
        source_ids=["support-window-placeholder-1"],
        event_time_ms=3000.0,
        available_at_ms=3100.0,
        revision_time_ms=3200.0,
        metric_key="support_load_mean",
        value=None,
        unit="N",
        quality=0.0,
        status="unavailable",
        reason="scale_algorithm_not_in_a01_batch",
        scope={"session_id": "sess-demo", "support_window_id": "support-window-placeholder-1"},
        version="v1",
    )
    return [weight, weight_metric, placeholder, window, support_metric]


FEATURE_SPEC = {
    "feature_id": "emg_stats_14d",
    "feature_version": "1.0.0",
    "feature_scope": "whole_session",
    "mdf_profile": "welch_v04",
    "branch": "raw",
    "sampling_rate_hz": 500.0,
    "window_type": "hann_periodic",
    "window_samples": 256,
    "overlap_samples": 128,
    "band_hz": [20, 210],
    "algorithm_version": "welch_v04",
}


def frozen_minima_bundle():
    pose_review = rec(
        "evidence",
        "ev-pose-review-1",
        source_ids=["rep-1", "stream-imu-1"],
        event_time_ms=4300.0,
        available_at_ms=4400.0,
        revision_time_ms=4500.0,
        kind="pose_review",
        subject_ids=["rep-1"],
        quality=0.88,
        status="available",
        payload={
            "initial_class": "curl",
            "reviewed_class": "curl",
            "outcome": "accepted",
            "orientation_confidence": 0.88,
        },
    )
    whole_emg = rec(
        "evidence",
        "ev-whole-session-emg-1",
        source_ids=["stream-emg-1", "cov-emg-1"],
        event_time_ms=7200.0,
        available_at_ms=7300.0,
        revision_time_ms=7400.0,
        kind="whole_session_emg_features",
        subject_ids=["stream-emg-1"],
        quality=0.9,
        status="available",
        feature_spec=copy.deepcopy(FEATURE_SPEC),
        payload={
            "feature_scope": "whole_session",
            "feature_version": "1.0.0",
            "feature_vector_names": ["rms_uV", "mdf_hz"],
            "feature_vector": [123.4, 78.56],
            "synthetic": True,
        },
    )
    # Amplitude classification is a separate evidence layer: it must never
    # rewrite rep-1's confirmed/countable counting state.
    rom_assessment = rec(
        "evidence",
        "ev-rom-short-1",
        source_ids=["rep-1", "stream-video-1"],
        event_time_ms=4300.0,
        available_at_ms=4500.0,
        revision_time_ms=4600.0,
        kind="rom_assessment",
        subject_ids=["rep-1"],
        quality=0.8,
        status="available",
        payload={
            "rom_class": "below_target",
            "classification_scope": "amplitude_only",
            "note": "does not alter repetition.status or repetition.countable",
        },
    )
    return [pose_review, whole_emg, rom_assessment]


def write_json(path: Path, value, *, allow_nan: bool = False) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=allow_nan) + "\n",
        encoding="utf-8",
    )


def build_invalids(base):
    valid_by_id = {item["id"]: item for item in base}

    cases: list[dict] = []

    negative = copy.deepcopy(valid_by_id["phase-conc-rep1"])
    negative["id"] = "phase-negative-duration"
    negative["start_ms"] = 3300.0
    negative["end_ms"] = 3100.0
    write_json(INVALID / "negative_duration.json", negative)
    cases.append(
        {
            "file": "negative_duration.json",
            "mode": "single",
            "expected_code": "INVALID_INTERVAL",
            "description": "half-open phase interval with end_ms < start_ms",
        }
    )

    bad_quality = copy.deepcopy(valid_by_id["metric-zero-rep1"])
    bad_quality["id"] = "metric-quality-overflow"
    bad_quality["quality"] = 1.2
    write_json(INVALID / "quality_out_of_range.json", bad_quality)
    cases.append(
        {
            "file": "quality_out_of_range.json",
            "mode": "single",
            "expected_code": "SCHEMA_MAXIMUM",
            "description": "quality=1.2 is outside [0,1]",
        }
    )

    nonfinite = copy.deepcopy(valid_by_id["metric-zero-rep1"])
    nonfinite["id"] = "metric-nonfinite-value"
    nonfinite["value"] = float("nan")
    write_json(INVALID / "nonfinite_number.json", nonfinite, allow_nan=True)
    cases.append(
        {
            "file": "nonfinite_number.json",
            "mode": "single",
            "expected_code": "NON_FINITE_NUMBER",
            "description": "deliberately non-standard NaN token; a strict parser must reject it",
        }
    )

    bad_unit = copy.deepcopy(valid_by_id["metric-zero-rep1"])
    bad_unit["id"] = "metric-invalid-unit"
    bad_unit["unit"] = "banana"
    write_json(INVALID / "illegal_unit.json", bad_unit)
    cases.append(
        {
            "file": "illegal_unit.json",
            "mode": "single",
            "expected_code": "SCHEMA_ENUM",
            "description": "unit token outside the v1 Unit enum",
        }
    )

    no_reason = copy.deepcopy(valid_by_id["metric-mdf-rep1"])
    no_reason["id"] = "metric-missing-reason"
    no_reason.pop("reason", None)
    write_json(INVALID / "missing_reason.json", no_reason)
    cases.append(
        {
            "file": "missing_reason.json",
            "mode": "single",
            "expected_code": "MISSING_REASON",
            "description": "null metric with status=unavailable and no reason",
        }
    )

    cycle_a = rec(
        "candidate",
        "cycle-cand-a",
        source_ids=["stream-emg-1"],
        event_time_ms=10000.0,
        available_at_ms=10100.0,
        revision_time_ms=10200.0,
        kind="repetition",
        side="left",
        source_path="emg_main",
        start_ms=10000.0,
        end_ms=11000.0,
        score=0.8,
        status="superseded",
        countable=False,
        supersedes=["cycle-cand-b"],
        replaced_by=["cycle-cand-b"],
    )
    cycle_b = copy.deepcopy(cycle_a)
    cycle_b["id"] = "cycle-cand-b"
    cycle_b["supersedes"] = ["cycle-cand-a"]
    cycle_b["replaced_by"] = ["cycle-cand-a"]
    write_json(INVALID / "reference_cycle.json", [cycle_a, cycle_b])
    cases.append(
        {
            "file": "reference_cycle.json",
            "mode": "append_base",
            "expected_code": "LINEAGE_CYCLE",
            "description": "two candidates supersede/replace each other symmetrically; a lineage cycle",
        }
    )

    stitch = rec(
        "signal_slice",
        "slice-cross-clock-invalid",
        stream_id="stream-emg-1",
        clock_segment_id="clock-emg-2",
        continuity_id="cont-emg-reset-1",
        start_sample_index=15000,
        end_sample_index=15100,
        start_ms=30000.0,
        end_ms=30300.0,
        available_at_ms=30400.0,
        revision_time_ms=30500.0,
    )
    write_json(INVALID / "cross_clock_stitch.json", stitch)
    cases.append(
        {
            "file": "cross_clock_stitch.json",
            "mode": "append_base",
            "expected_code": "CROSS_CLOCK_STITCH",
            "description": "a slice binds clock-emg-2 to the old clock-emg-1 stream; cannot stitch clocks",
        }
    )

    invalid_ref = copy.deepcopy(valid_by_id["metric-zero-rep1"])
    invalid_ref["id"] = "metric-dangling-rep"
    invalid_ref["scope"] = {"rep_id": "rep-does-not-exist"}
    write_json(INVALID / "missing_reference.json", invalid_ref)
    cases.append(
        {
            "file": "missing_reference.json",
            "mode": "append_base",
            "expected_code": "REFERENCE_NOT_FOUND",
            "description": "metric scope points to a repetition absent from the collection",
        }
    )

    bad_wm = copy.deepcopy(valid_by_id["wm-path-base-1"])
    bad_wm["id"] = "wm-bad-min"
    bad_wm["watermark_ms"] = 501.0
    write_json(INVALID / "watermark_not_min.json", bad_wm)
    cases.append(
        {
            "file": "watermark_not_min.json",
            "mode": "append_base",
            "expected_code": "WATERMARK_VALUE_MISMATCH",
            "description": "watermark_ms is not the minimum of the required coverage right bounds",
        }
    )

    bad_cov = copy.deepcopy(valid_by_id["cov-emg-1"])
    bad_cov["id"] = "cov-emg-wrong-right"
    bad_cov["sample_count"] = 249
    bad_cov["coverage_right_ms"] = 500.0
    write_json(INVALID / "coverage_wrong_right.json", bad_cov)
    cases.append(
        {
            "file": "coverage_wrong_right.json",
            "mode": "append_base",
            "expected_code": "COVERAGE_RIGHT_MISMATCH",
            "description": "249 samples at 500 Hz cannot claim a 500 ms coverage right bound",
        }
    )

    overlap_binding = rec(
        "binding_segment",
        "bind-emg-overlap",
        device_id="dev-emg-1",
        session_id="sess-demo",
        subject_id="subject-demo",
        body_site="forearm",
        side="left",
        placement_orientation="anterior_long_axis_distal",
        started_at_ms=10000.0,
        ended_at_ms=20000.0,
        calibration_id=None,
    )
    write_json(INVALID / "binding_overlap.json", overlap_binding)
    cases.append(
        {
            "file": "binding_overlap.json",
            "mode": "append_base",
            "expected_code": "BINDING_INTERVAL_OVERLAP",
            "description": "new binding on the same device overlaps the still-open existing binding",
        }
    )

    write_json(INVALID / "index.json", {"cases": cases})


def runtime_envelopes():
    return [
        {
            "envelope_version": CONTRACT_VERSION,
            "message_id": "demo-0001",
            "kind": "candidate.observed",
            "time_scale": "T1",
            "session_id": "sess-demo",
            "set_id": "set-demo-1",
            "rep_id": None,
            "set_revision": 0,
            "event_time_ms": 1000.0,
            "available_at_ms": 1260.0,
            "source_ids": ["stream-emg-1", "stream-imu-1"],
            "dedupe_key": "test:stream-emg-1:clock-emg-1:seq-100",
            "task": None,
            "payload": {"candidate": {"start_ms": 1000.0, "end_ms": 1200.0}},
            "reference_snapshot": None,
        },
        {
            "envelope_version": CONTRACT_VERSION,
            "kind": "session.analyze",
            "time_scale": "T4",
            "session_id": "sess-demo",
            "set_id": None,
            "rep_id": None,
            "set_revision": 0,
            "event_time_ms": 0.0,
            "available_at_ms": 7200.0,
            "source_ids": ["stream-emg-1"],
            "dedupe_key": "analyze:sess-demo",
            "task": "post_set_review",
            "payload": {},
        },
    ]


def main() -> None:
    valid_files = {
        "00_base_bundle.json": base_bundle(),
        "01_split_long_into_two.json": split_bundle(),
        "02_bilateral_one_two_members.json": bilateral_bundle(),
        "03_visual_occlusion.json": occlusion_bundle(),
        "04_independent_measurement.json": independent_measurement_bundle(),
        "05_frozen_evidence_minima.json": frozen_minima_bundle(),
    }
    ALL_RECORDS: list = []
    for name, records in valid_files.items():
        write_json(VALID / name, records)
        ALL_RECORDS.extend(records)
    write_json(VALID / "all_valid.json", ALL_RECORDS)
    write_json(E / "tests" / "fixtures" / "contracts" / "valid_envelopes.json", runtime_envelopes())
    build_invalids(valid_files["00_base_bundle.json"])
    print(f"wrote {len(ALL_RECORDS)} valid records in {len(valid_files)} bundles")


if __name__ == "__main__":
    main()
