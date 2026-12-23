from __future__ import annotations

import math

import numpy as np

from smartmuscle.detection import (
    BASE_FEATURES,
    BASELINE_OFFSETS,
    CAUSAL_OFFSETS,
    CAUSAL_STREAMING,
    MODE_COMPONENTS,
    MODES,
    OFFLINE_BASELINE,
    build_base_features,
    build_window_features,
    feature_columns,
    feature_spec,
    feature_version,
    labels_from_reference_events,
    global_sample_indices,
    fold_sample_rows,
    table_summary,
    FoldSpec,
)
from smartmuscle.detection.features import (
    emg_base_from_bins,
    flex_base_from_bins,
    imu_base_from_bins,
)


def _arrays(n: int = 60, seed: int = 7):
    rng = np.random.default_rng(seed)
    emg = rng.normal(100.0, 20.0, size=n * 50)
    imu = rng.normal(0.0, 1.0, size=(n * 10, 9))
    flex = rng.normal(1000.0, 10.0, size=n * 5)
    return emg, imu, flex


def test_three_way_55_columns_exact_order_units_and_offsets():
    cols = feature_columns(OFFLINE_BASELINE, "emg_imu_flex")
    assert len(cols) == 55
    expected = []
    for mod in ("emg", "imu", "flex"):
        for off in BASELINE_OFFSETS:
            for base_name, unit in BASE_FEATURES[mod]:
                expected.append((mod, off, base_name, unit))
    got = [(c.modality, c.offset_bins, c.base_name, c.unit) for c in cols]
    assert got == expected
    # 模态分组顺序：EMG(10)→IMU(35)→FLEX(10)，不能按名字重排。
    assert [c.modality for c in cols[:10]] == ["emg"] * 10
    assert [c.modality for c in cols[10:45]] == ["imu"] * 35
    assert [c.modality for c in cols[45:]] == ["flex"] * 10
    # 每个模态先按 -4,-2,0,+2,+4，再拼下一模态。
    assert [cols[i].offset_bins for i in range(10)] == [-4, -4, -2, -2, 0, 0, 2, 2, 4, 4]
    assert cols[0].name == "emg_log1p_rms_uv[offset=-4bin]"
    assert cols[-1].name == "flex_delta_diff_scaled_adc[offset=+4bin]"
    spec = feature_spec(OFFLINE_BASELINE, "emg_imu_flex")
    assert spec["dimension"] == 55
    assert spec["offsets_bins"] == [-4, -2, 0, 2, 4]
    assert spec["feature_version"] == feature_version(OFFLINE_BASELINE)
    assert feature_version(CAUSAL_STREAMING) != feature_version(OFFLINE_BASELINE)


def test_all_seven_modes_have_expected_dimensions_for_both_profiles():
    expect = {"emg": 10, "imu": 35, "flex": 10, "emg_imu": 45,
              "emg_flex": 20, "imu_flex": 45, "emg_imu_flex": 55}
    for profile in (OFFLINE_BASELINE, CAUSAL_STREAMING):
        for mode, dim in expect.items():
            cols = feature_columns(profile, mode)
            assert len(cols) == dim
            assert [c.modality for c in cols][0] == MODE_COMPONENTS[mode][0]
    assert set(MODES) == set(expect)


def test_base_features_manual_values_and_column_order():
    n = 50
    rng = np.random.default_rng(0)
    e = rng.normal(0.0, 3.0, size=(n, 50))
    imu = rng.normal(0.0, 1.0, size=(n, 10, 9))
    f = rng.normal(1200.0, 8.0, size=(n, 5))
    base, rest = build_base_features(e.reshape(-1), imu.reshape(-1, 9), f.reshape(-1), n_bins=n)
    rms = np.sqrt(np.mean(e ** 2, axis=1))
    assert rest.emg_rms_median_uv == float(np.median(rms[:50]))
    assert np.allclose(base["emg"][:, 0], np.log1p(rms))
    assert np.allclose(base["emg"][:, 1],
                       np.log((1.0 + rms) / (1.0 + np.median(rms[:50]))))
    # IMU 7 列 = [log1p(mean(|gyro|_2)*180/pi), gx均值, gy均值, gz均值,
    #            ax-rest, ay-rest, az-rest]
    mm = imu.mean(axis=1)
    gyro_norm = np.linalg.norm(imu[:, :, 3:6], axis=2).mean(axis=1) * 180.0 / math.pi
    exp_imu = np.column_stack([
        np.log1p(gyro_norm), mm[:, 3], mm[:, 4], mm[:, 5],
        mm[:, 0] - np.median(mm[:50, 0]),
        mm[:, 1] - np.median(mm[:50, 1]),
        mm[:, 2] - np.median(mm[:50, 2]),
    ])
    assert np.allclose(base["imu"], exp_imu, rtol=1e-13, atol=1e-13)
    # FLEX 的 median 是前 250 个原始点的 median（不是箱均值 median），
    # 且差分首项为 0。
    assert rest.flex_median_adc == float(np.median(f[:50].reshape(-1)))
    mean_med = float(np.median(f[:50].mean(axis=1)))
    # Also ensure test data actually separates the two references.
    flex_scaled = (f.mean(axis=1) - rest.flex_median_adc) / 100000.0
    assert np.allclose(base["flex"][:, 0], flex_scaled)
    assert np.allclose(base["flex"][:, 1], np.r_[0.0, np.diff(flex_scaled)])
    assert base["flex"][0, 1] == 0.0


def test_flex_reference_is_raw_points_not_bin_means():
    f = np.zeros((50, 5), dtype=float)
    f[:, 0] = np.arange(50, dtype=float) * 100.0
    emg = np.ones(2500, dtype=float)
    imu = np.zeros((500, 9), dtype=float)
    base, rest = build_base_features(emg, imu, f.reshape(-1), n_bins=50)
    assert rest.flex_median_adc == float(np.median(f[:50])) == 0.0
    assert float(np.median(f.mean(axis=1))) != rest.flex_median_adc
    exp_scaled = (f.mean(axis=1) - 0.0) / 100000.0
    assert np.allclose(base["flex"][:, 0], exp_scaled)
    assert np.allclose(base["flex"][:, 1], np.r_[0.0, np.diff(exp_scaled)])
    assert flex_base_from_bins(f, type(rest)(
        None, (0.0, 0.0, 0.0), 0.0))[:, 0].shape == (50,)


def test_emg_and_imu_rest_reference_formulas():
    n = 50
    # EMG: first 50-bin RMS values are exactly 2..51 (all samples within bin constant).
    rms_vals = np.arange(2.0, 52.0)
    e = np.repeat(rms_vals, 50)
    imu = np.zeros((n, 10, 9))
    imu[:, :, 0] = np.arange(n)[:, None]  # ax bin mean == bin index
    imu[:, :, 1] = -np.arange(n)[:, None]
    imu[:, :, 2] = 3.0
    f = np.arange(250.0).reshape(n, 5)
    base, rest = build_base_features(e, imu, f.reshape(-1), n_bins=n)
    assert rest.emg_rms_median_uv == float(np.median(rms_vals))
    assert rest.imu_accel_median_m_s2 == (float(np.median(np.arange(n))),
                                          float(np.median(-np.arange(n))), 3.0)
    # Median of 0..49 = 24.5, median of -0..-49 = -24.5.
    assert base["imu"][0, 4] == 0.0 - 24.5
    assert base["imu"][0, 5] == 0.0 + 24.5
    assert base["imu"][0, 6] == 0.0
    # EMG log ratio uses the same median reference.
    expected_ratio = np.log((1.0 + rms_vals) / (1.0 + float(np.median(rms_vals))))
    assert np.allclose(base["emg"][:, 1], expected_ratio)


def test_imu_per_point_gyro_norm_does_not_cancel_opposite_vectors():
    n = 50
    imu = np.zeros((n, 10, 9), dtype=float)
    # Within bin 0: +x and -x equal magnitude -> vector mean is zero,
    # but per-point norm mean is 1 rad/s.
    imu[0, 0, 3] = 1.0
    imu[0, 1, 3] = -1.0
    pre = imu_base_from_bins(imu, type("R", (), {"imu_accel_median_m_s2": (0.0, 0.0, 0.0)})())
    want = np.log1p((1.0 + 1.0) / 10.0 * 180.0 / math.pi)
    assert pre[0, 0] == want
    assert pre[0, 1:4].tolist() == [0.0, 0.0, 0.0]
    # If one incorrectly took the vector mean first, the log feature would be 0.
    assert pre[0, 0] > 0.0
    # gx/gy/gz mean columns still reflect the vector means (0 for x).
    imu[0, 0, 4] = 2.0
    pre2 = imu_bin_pre_rest = imu_base_from_bins(
        imu, type("R", (), {"imu_accel_median_m_s2": (0.0, 0.0, 0.0)})()
    )
    assert pre2[0, 2] == 0.2  # gy mean = 2/10
    assert pre2[0, 0] > 0.0


def test_window_offsets_edge_padding_and_float32_cast():
    n = 12
    base = {
        "emg": np.arange(n * 2, dtype=np.float64).reshape(n, 2) + 1.0,
        "imu": np.arange(n * 7, dtype=np.float64).reshape(n, 7) + 100.0,
        "flex": np.arange(n * 2, dtype=np.float64).reshape(n, 2) + 1000.0,
    }
    for profile, offsets in ((OFFLINE_BASELINE, BASELINE_OFFSETS),
                             (CAUSAL_STREAMING, CAUSAL_OFFSETS)):
        F = build_window_features(base, "emg_imu_flex", profile)
        assert F.dtype == np.float32
        assert F.shape == (n, 55)
        expected = []
        for k in range(n):
            row = []
            for mod in ("emg", "imu", "flex"):
                for off in offsets:
                    j = min(max(k + off, 0), n - 1)
                    row.append(base[mod][j])
            expected.append(np.concatenate(row))
        expected = np.asarray(expected, dtype=np.float32)
        assert np.array_equal(F, expected)
        # explicit edge examples
        if profile == CAUSAL_STREAMING:
            # at k=0 every offset clamps to bin 0: five copies of all 11 base values
            row0 = F[0][0:10].reshape(5, 2)  # emg group, 5 offsets x 2 cols
            assert np.allclose(row0, np.tile(base["emg"][0], (5, 1)), rtol=0, atol=0)
        else:
            # at k=0 offsets -4,-2 clamp to 0; +2,+4 to bin 2,4
            emg_part = F[0, 0:10].reshape(5, 2)
            assert np.array_equal(emg_part[0], base["emg"][0].astype(np.float32))
            assert np.array_equal(emg_part[3], base["emg"][2].astype(np.float32))
            assert np.array_equal(emg_part[4], base["emg"][4].astype(np.float32))


def test_causal_window_ignores_future_bins_but_baseline_uses_them():
    n = 60
    emg, imu, flex = _arrays(n)
    base, _ = build_base_features(emg, imu, flex, n_bins=n)
    k = 40
    base2 = {m: np.array(v, copy=True) for m, v in base.items()}
    for m in base2:
        base2[m][k + 1:] += 12345.0
    for mode in ("emg", "imu", "emg_imu", "emg_imu_flex"):
        Fc = build_window_features(base, mode, CAUSAL_STREAMING)
        Fc2 = build_window_features(base2, mode, CAUSAL_STREAMING)
        assert np.array_equal(Fc[: k + 1], Fc2[: k + 1])
        # causal feature at k may only use bins <= k
        assert not np.array_equal(Fc[k + 1 :], Fc2[k + 1 :])
        Fb = build_window_features(base, mode, OFFLINE_BASELINE)
        Fb2 = build_window_features(base2, mode, OFFLINE_BASELINE)
        assert not np.array_equal(Fb[k], Fb2[k])  # baseline legitimately sees k+1..k+4


def test_labels_use_center_50_plus_100k_half_open():
    events = [
        {"start_ms": 0.0, "end_ms": 150.0},      # centers 50,150 -> only 50 active
        {"start_ms": 250.0, "end_ms": 301.0},    # center 250 active; 350 not
        {"start_ms": 449.999, "end_ms": 550.0},  # center 450,550? 550 not <550
    ]
    lab = labels_from_reference_events(events, n_bins=10)
    assert lab.tolist() == [True, False, True, False, True, False, False, False, False, False]
    # equality at end: centre == end_ms is excluded
    assert not labels_from_reference_events([{"start_ms": 0.0, "end_ms": 50.0}], n_bins=2)[0]


def test_global_sampling_rng_original_100_row_order_and_fold_rebuild():
    table = global_sample_indices()
    assert table.shape == (100, 240)
    assert table.dtype == np.int32
    for row in table:
        assert len(np.unique(row)) == 240
        assert np.all(row[1:] > row[:-1])
        assert row[0] >= 0 and row[-1] < 3600
    manual = []
    rng = np.random.default_rng(20261130)
    for _ in range(100):
        manual.append(np.sort(rng.choice(3600, 240, replace=False)))
    assert np.array_equal(table, np.stack(manual))
    sm = table_summary(table)
    assert sm["shape"] == [100, 240] and sm["sorted_rows"] is True
    assert sm["row_order"] == "sessions.csv original 100-row order"
    # Single-fold path rebuilds the WHOLE 100-row table, including the 5 held-out rows.
    test_rows = [2, 22, 42, 62, 82]
    train_rows = tuple(x for x in range(2, 102) if x not in test_rows)
    spec = FoldSpec(fold_id="fold-test", fold_index=0,
                    train_rows=train_rows, test_rows=tuple(test_rows))
    r = fold_sample_rows(spec)
    assert np.array_equal(r["table"], table)
    assert r["test_session_indices"] == [0, 20, 40, 60, 80]
    assert np.array_equal(r["test_rows"], table[[0, 20, 40, 60, 80]])
    assert r["train_rows"].shape == (95, 240)
    assert r["summary"]["table_sha256"] == sm["table_sha256"]
