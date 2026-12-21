"""A13-01: joint angle math, coordinate normalization, mirror and occlusion."""

from __future__ import annotations

import copy
import math

import numpy as np
import pytest

from a13_helpers import (
    curl_series,
    curl_frame,
    mirror_frames,
    point,
    scale_resolution_frames,
    to_pixel_frames,
)
from smartmuscle.vision import VisionInputError, extract_trajectory


def _pixel_frame(t_ms, shoulder, elbow, wrist, hip, **extra):
    frame = {
        "t_ms": float(t_ms),
        "width": 1000.0,
        "height": 1000.0,
        "coord_space": "pixel",
        "keypoints": {
            "shoulder": point(*shoulder),
            "elbow": point(*elbow),
            "wrist": point(*wrist),
            "hip": point(*hip),
        },
        "source_id": "video-cam-1",
        "session_id": "sess-a13-synth",
    }
    frame.update(extra)
    return frame


def test_opposite_vectors_give_180_and_orthogonal_give_90():
    frames = [
        _pixel_frame(0.0, (200, 100), (100, 100), (0, 100), (100, 400)),  # 180 deg
        _pixel_frame(33.0, (200, 100), (100, 100), (100, 200), (100, 400)),  # 90 deg
    ]
    traj = extract_trajectory(frames, "side", "right")
    assert traj.elbow_angle_deg[0] == pytest.approx(180.0, abs=1e-9)
    assert traj.elbow_angle_deg[1] == pytest.approx(90.0, abs=1e-9)
    assert traj.visible == (True, True)
    assert traj.elbow_confidence == pytest.approx((0.95, 0.95))


def test_zero_length_bone_is_unavailable_not_zero():
    frames = [_pixel_frame(0.0, (100, 100), (100, 100), (200, 100), (100, 400))]
    traj = extract_trajectory(frames, "side", "right")
    assert traj.elbow_angle_deg == (None,)
    assert traj.visible == (False,)
    assert traj.reasons[0]["elbow"] == "degenerate_upper_arm"
    assert traj.elbow_confidence == (0.0,)

    frames = [_pixel_frame(0.0, (200, 100), (100, 100), (100, 100), (100, 400))]
    traj = extract_trajectory(frames, "side", "right")
    assert traj.elbow_angle_deg == (None,)
    assert traj.reasons[0]["elbow"] == "degenerate_forearm"


def test_resolution_and_mirror_invariance_are_within_tolerance():
    frames = curl_series([(45.0, 165.0), (45.0, 165.0)])
    base = extract_trajectory(frames, "side", "right")

    scaled = extract_trajectory(scale_resolution_frames(frames, 2.0), "side", "right")
    assert np.allclose(base.elbow_angle_deg, scaled.elbow_angle_deg, atol=1e-9)

    mirrored = extract_trajectory(mirror_frames(frames), "side", "right")
    assert mirrored.mirrored is True
    assert np.allclose(base.elbow_angle_deg, mirrored.elbow_angle_deg, atol=1e-9)
    assert np.allclose(base.upper_arm_trunk_deg, mirrored.upper_arm_trunk_deg, atol=1e-9)
    assert np.allclose(base.wrist_above_shoulder, mirrored.wrist_above_shoulder, atol=1e-9)

    pixel = extract_trajectory(to_pixel_frames(frames), "side", "right")
    assert np.allclose(base.elbow_angle_deg, pixel.elbow_angle_deg, atol=1e-9)


def test_normalized_coordinates_use_isotropic_image_pixels():
    # Same pixel skeleton described as normalized coordinates on a 640x480 frame.
    width, height = 640.0, 480.0
    frames = [
        _pixel_frame(0.0, (400, 100), (200, 100), (200, 300), (200, 400)),
    ]
    pixel = extract_trajectory(frames, "side", "right")
    normalized = []
    for frame in frames:
        cloned = copy.deepcopy(frame)
        cloned["width"], cloned["height"] = width, height
        cloned["coord_space"] = "normalized"
        for keypoint in cloned["keypoints"].values():
            keypoint["x"] /= width
            keypoint["y"] /= height
        normalized.append(cloned)
    norm = extract_trajectory(normalized, "side", "right")
    assert pixel.elbow_angle_deg[0] == pytest.approx(90.0, abs=1e-9)
    assert norm.elbow_angle_deg[0] == pytest.approx(pixel.elbow_angle_deg[0], abs=1e-9)


def test_side_selects_anatomical_landmarks_not_screen_side():
    # left elbow: 90 deg; right elbow: 180 deg.  Both sets exist in one frame.
    keypoints = {
        "left_shoulder": point(200, 100),
        "left_elbow": point(100, 100),
        "left_wrist": point(100, 200),
        "left_hip": point(100, 400),
        "right_shoulder": point(800, 100),
        "right_elbow": point(900, 100),
        "right_wrist": point(1000, 100),
        "right_hip": point(900, 400),
    }
    frame = {
        "t_ms": 0.0,
        "width": 1000.0,
        "height": 1000.0,
        "coord_space": "pixel",
        "keypoints": keypoints,
        "source_id": "video-cam-1",
    }
    left = extract_trajectory([frame], "side", "left")
    right = extract_trajectory([frame], "side", "right")
    assert left.elbow_angle_deg[0] == pytest.approx(90.0, abs=1e-9)
    assert right.elbow_angle_deg[0] == pytest.approx(180.0, abs=1e-9)

    # Mirroring changes screen positions and sets mirrored=True, but the
    # anatomical left labels still point at the same bones.
    mirrored = copy.deepcopy(frame)
    mirrored["mirrored"] = True
    for keypoint in mirrored["keypoints"].values():
        keypoint["x"] = 1000.0 - keypoint["x"]
    left_m = extract_trajectory([mirrored], "side", "left")
    assert left_m.elbow_angle_deg[0] == pytest.approx(90.0, abs=1e-9)


def test_hip_occlusion_keeps_trusted_elbow_but_withholds_trunk():
    frames = curl_series([(45.0, 165.0)], hip_confidence=0.10)
    traj = extract_trajectory(frames, "side", "right")
    assert all(value is not None for value in traj.elbow_angle_deg)
    assert all(value is None for value in traj.upper_arm_trunk_deg)
    assert all(value is None for value in traj.trunk_from_vertical_deg)
    assert all(value is None for value in traj.trunk_lean_signed_deg)
    assert traj.reasons[0]["upper_arm_trunk"] == "low_confidence_hip"
    assert traj.reasons[0]["trunk"] == "low_confidence_hip"


def test_low_confidence_elbow_is_unavailable():
    frames = [
        curl_frame(0.0, 90.0, confidence_override={"elbow": 0.2}),
        curl_frame(33.0, 91.0, confidence_override={"elbow": 0.2}),
    ]
    traj = extract_trajectory(frames, "side", "right")
    assert traj.elbow_angle_deg == (None, None)
    assert traj.reasons[0]["elbow"] == "low_confidence_elbow"
    assert traj.visible == (False, False)


def test_upper_arm_trunk_trunk_vertical_and_wrist_height_conventions():
    frames = [
        _pixel_frame(0.0, (100, 100), (100, 250), (100, 400), (100, 400)),  # 0 deg arm trunk
        _pixel_frame(33.0, (100, 100), (250, 100), (250, 250), (100, 400)),  # 90 deg
        _pixel_frame(66.0, (100, 100), (100, -50), (100, -100), (100, 400)),  # 180 deg
    ]
    traj = extract_trajectory(frames, "side", "right")
    assert traj.upper_arm_trunk_deg[0] == pytest.approx(0.0, abs=1e-9)
    assert traj.upper_arm_trunk_deg[1] == pytest.approx(90.0, abs=1e-9)
    assert traj.upper_arm_trunk_deg[2] == pytest.approx(180.0, abs=1e-9)

    # trunk relative to image-down and signed lean
    assert traj.trunk_from_vertical_deg[0] == pytest.approx(0.0, abs=1e-9)
    assert traj.trunk_lean_signed_deg[0] == pytest.approx(0.0, abs=1e-9)

    lean_right = _pixel_frame(0.0, (100, 100), (100, 250), (100, 400), (200, 400))
    lean_left = _pixel_frame(0.0, (100, 100), (100, 250), (100, 400), (0, 400))
    tr = extract_trajectory([lean_right], "side", "right")
    tl = extract_trajectory([lean_left], "side", "right")
    expected = math.degrees(math.atan2(100.0, 300.0))
    assert tr.trunk_from_vertical_deg[0] == pytest.approx(expected, abs=1e-9)
    assert tl.trunk_from_vertical_deg[0] == pytest.approx(expected, abs=1e-9)
    assert tr.trunk_lean_signed_deg[0] == pytest.approx(-expected, abs=1e-9)
    assert tl.trunk_lean_signed_deg[0] == pytest.approx(expected, abs=1e-9)

    # wrist above shoulder -> positive ratio (body_scale = 300)
    assert traj.wrist_above_shoulder[0] == pytest.approx((100 - 400) / 300.0, abs=1e-9)
    assert traj.wrist_above_shoulder[2] == pytest.approx((100 - (-100)) / 300.0, abs=1e-9)
    assert traj.wrist_above_shoulder[2] > 0.0
    assert traj.wrist_above_shoulder[0] < 0.0


def test_long_gap_position_change_and_mirror_change_split_segments():
    frames = curl_series([(45.0, 165.0), (45.0, 165.0)])
    for frame in frames:
        if frame["t_ms"] >= 1200.0:
            frame["binding_id"] = "bind-cam-2"
    traj = extract_trajectory(frames, "side", "right")
    assert "position_change" in traj.break_before

    gapped = [frame for frame in frames if not (600.0 < frame["t_ms"] < 1000.0)]
    traj_gap = extract_trajectory(gapped, "side", "right")
    assert "long_gap" in traj_gap.break_before

    flipped = copy.deepcopy(frames)
    flipped[len(flipped) // 2]["mirrored"] = not bool(flipped[0].get("mirrored"))
    traj_mirror = extract_trajectory(flipped, "side", "right")
    assert "mirror_change" in traj_mirror.break_before


def test_sort_deduplicate_duplicate_timestamps_and_strictly_increasing_time():
    frames = curl_series([(45.0, 165.0), (45.0, 165.0)])
    base = extract_trajectory(frames, "side", "right")
    shuffled = list(reversed(frames)) + [copy.deepcopy(frames[5])]
    traj = extract_trajectory(shuffled, "side", "right")
    assert all(traj.t_ms[i] < traj.t_ms[i + 1] for i in range(len(traj.t_ms) - 1))
    assert traj.diagnostics["duplicate_timestamps_dropped"] == 1
    assert traj.t_ms == base.t_ms
    assert np.allclose(traj.elbow_angle_deg, base.elbow_angle_deg, atol=0.0)


def test_bad_inputs_raise_stable_codes():
    frame = curl_frame(0.0, 90.0)
    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([], "side", "right")
    assert exc.value.code == "empty_frames"

    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([frame], "side", "up")
    assert exc.value.code == "invalid_side"

    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([frame], "", "right")
    assert exc.value.code == "invalid_view"

    no_time = copy.deepcopy(frame)
    del no_time["t_ms"]
    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([no_time], "side", "right")
    assert exc.value.code == "missing_time"

    no_size = copy.deepcopy(frame)
    del no_size["width"], no_size["height"]
    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([no_size], "side", "right")
    assert exc.value.code == "missing_frame_size"

    bad_time = copy.deepcopy(frame)
    bad_time["t_ms"] = float("nan")
    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([bad_time], "side", "right")
    assert exc.value.code == "non_finite_time"

    bad_conf = copy.deepcopy(frame)
    bad_conf["keypoints"]["right_elbow"]["confidence"] = 1.5
    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([bad_conf], "side", "right")
    assert exc.value.code == "invalid_confidence"

    mixed = copy.deepcopy(frame)
    mixed["session_id"] = "sess-other"
    with pytest.raises(VisionInputError) as exc:
        extract_trajectory([frame, mixed], "side", "right")
    assert exc.value.code == "mixed_session_ids"


def test_trajectory_to_a11_mapping_has_required_fields():
    traj = extract_trajectory(curl_series([(45.0, 165.0)]), "side", "right")
    payload = traj.to_a11_elbow_trajectory()
    assert set(payload) == {
        "t_ms", "elbow_angle_deg", "visible", "confidence", "view", "side",
        "qualified", "source_ids", "version",
    }
    assert payload["qualified"] is True
    assert payload["view"] == "side"
    assert payload["side"] == "right"
    assert len(payload["t_ms"]) == traj.n_frames
    assert all(0.0 <= value <= 1.0 for value in payload["confidence"])
    assert payload["version"].startswith("A13-")
