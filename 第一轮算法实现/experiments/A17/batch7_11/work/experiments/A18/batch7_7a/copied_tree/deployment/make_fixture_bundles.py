#!/usr/bin/env python3
"""Write the two hand-authored *fixture* bundles used by A17 7A parity tests.

These are NOT trained models and NOT from A05/A08/A10.  They are intentionally
tiny, explicitly marked ``evidence_level=synthetic_fixture_not_a_source_model``
and ``deployable=false`` so they can never be mistaken for a deployment bundle.
They exercise serialization, ``<=`` threshold equality, float32-adjacent inputs,
multi-tree averaging, class-order argmax and exact probability ties.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[1]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from deployment.export_model import (  # noqa: E402
    BUNDLE_SCHEMA,
    EXPORTER_VERSION,
    EXPORTED_AT_DEFAULT,
    FOREST_SCHEMA,
    _inference_block,
    forest_counts,
    json_bytes,
    load_config,
    sha256_bytes,
    validate_forest,
)


def _leaf(n_nodes: int, left: list[int], right: list[int], feat: list[int], thr: list[float],
          value: list[list[float]], samples: list[int]) -> dict:
    return {
        "n_nodes": n_nodes,
        "children_left": left,
        "children_right": right,
        "feature": feat,
        "threshold": thr,
        "value": value,
        "n_node_samples": samples,
    }


def fixed_tree_forest() -> dict:
    """3 trees / 3 classes / 2 features.  See the test matrix in the docstring."""

    # tree 0: x<=1 -> [1,0,0]; else y<=-2 -> [0.5,0.5,0] else [0,0,1]
    t0 = _leaf(
        5,
        [1, -1, 3, -1, -1],
        [2, -1, 4, -1, -1],
        [0, -2, 1, -2, -2],
        [1.0, -2.0, -2.0, -2.0, -2.0],
        [
            [0.5, 0.25, 0.25],
            [1.0, 0.0, 0.0],
            [0.0, 0.25, 0.75],
            [0.5, 0.5, 0.0],
            [0.0, 0.0, 1.0],
        ],
        [10, 4, 6, 3, 3],
    )
    # tree 1: x<=1 -> [0.5,0.5,0] else [0,1,0]
    t1 = _leaf(
        3,
        [1, -1, -1],
        [2, -1, -1],
        [0, -2, -2],
        [1.0, -2.0, -2.0],
        [[0.25, 0.75, 0.0], [0.5, 0.5, 0.0], [0.0, 1.0, 0.0]],
        [8, 4, 4],
    )
    # tree 2: x<=1 -> [0,0,1] else [0.25,0.25,0.5]
    t2 = _leaf(
        3,
        [1, -1, -1],
        [2, -1, -1],
        [0, -2, -2],
        [1.0, -2.0, -2.0],
        [[0.125, 0.125, 0.75], [0.0, 0.0, 1.0], [0.25, 0.25, 0.5]],
        [8, 4, 4],
    )
    return {
        "schema_version": FOREST_SCHEMA,
        "layout": "fixture: same flat a17.forest_flat.v1 node arrays",
        "n_trees": 3,
        "n_features": 2,
        "n_classes": 3,
        "classes": ["alpha", "beta", "gamma"],
        "trees": [t0, t1, t2],
    }


def tie_forest() -> dict:
    """2 trees: x<=1 gives an exact [0.5,0.5] tie; x>1 gives [1,0]."""

    t0 = _leaf(
        3,
        [1, -1, -1],
        [2, -1, -1],
        [0, -2, -2],
        [1.0, -2.0, -2.0],
        [[0.75, 0.25], [0.5, 0.5], [1.0, 0.0]],
        [6, 3, 3],
    )
    t1 = _leaf(
        3,
        [1, -1, -1],
        [2, -1, -1],
        [0, -2, -2],
        [1.0, -2.0, -2.0],
        [[0.5, 0.5], [0.5, 0.5], [1.0, 0.0]],
        [6, 3, 3],
    )
    return {
        "schema_version": FOREST_SCHEMA,
        "layout": "fixture: same flat a17.forest_flat.v1 node arrays",
        "n_trees": 2,
        "n_features": 1,
        "n_classes": 2,
        "classes": ["alpha", "beta"],
        "trees": [t0, t1],
    }


def _manifest(bundle_id: str, forest: dict, names: list[str], units: list[str], description: str) -> dict:
    config = load_config()
    exported_at = str(config.get("exported_at_utc") or EXPORTED_AT_DEFAULT)
    counts = forest_counts(forest)
    # Note: forest sha/bytes are filled by the caller after serializing the exact bytes.
    return {
        "schema_version": BUNDLE_SCHEMA,
        "bundle_id": bundle_id,
        "bundle_version": "1.0.0",
        "exporter": EXPORTER_VERSION,
        "exported_at_utc": exported_at,
        "contract_version": "1.0.0",
        "evidence_level": "synthetic_fixture_not_a_source_model",
        "deployable": False,
        "streaming_eligible": False,
        "applicable_time_mode": "fixture_only",
        "applicable_stage": "unit-test fixture only (serialization / threshold equality / adjacent float / tie)",
        "channels": [],
        "description": description,
        "model": {
            "model_id": bundle_id,
            "model_version": "1.0.0",
            "module_version": "A17-FIXTURE",
            "model_kind": "fixed_tree_fixture",
            "classes": list(forest["classes"]),
            "class_order": list(forest["classes"]),
            "n_features": counts["n_features"],
            "n_estimators": counts["n_trees"],
            "seed": None,
            "thresholds": None,
            "training": {"training_run_id": "A17-FIXTURE-NOT-TRAINED", "fold_id": "fixture"},
            "estimator": {
                "class": "A17 hand-authored fixture (not sklearn fitted)",
                "classes": list(forest["classes"]),
                "n_estimators": counts["n_trees"],
            },
            "applicable_path": "fixture_only",
            "contract_version": "1.0.0",
        },
        "feature_spec": {
            "profile": "A17_FIXED_TREE_FIXTURE",
            "feature_id": bundle_id,
            "feature_version": "1.0.0",
            "feature_scope": "measurement",
            "mdf_profile": None,
            "mdf_required": False,
            "branch": "fixture",
            "sampling_rate_hz": None,
            "window_type": "none",
            "window_samples": None,
            "overlap_samples": None,
            "band_hz": None,
            "algorithm_version": "a17.fixture.v1.0.0",
            "names": names,
            "units": units,
            "dimension": len(names),
        },
        "preprocessing": {
            "note": "fixture only: no feature extraction is claimed; callers pass the named numbers directly"
        },
        "inference": _inference_block(config),
        "forest": {
            "path": "forest.json",
            "sha256": None,
            "bytes": None,
            "layout": FOREST_SCHEMA,
            "counts": counts,
        },
        "source": {
            "note": "A17 hand-authored fixed-tree fixture; NOT from A05/A08/A10 and NOT trained",
            "weights_sha256": None,
        },
        "validation": {
            "real_weights": False,
            "fixture": True,
            "is_frozen_deployment_backup": False,
            "streaming_eligible": False,
        },
        "known_limitations": [
            "synthetic fixture only; not a trained model; not deployable; must not enter runtime routing"
        ],
    }


def build_fixture(bundle_id: str, forest: dict, names: list[str], units: list[str], description: str) -> dict:
    validate_forest(forest)
    fbytes = json_bytes(forest)
    manifest = _manifest(bundle_id, forest, names, units, description)
    manifest["forest"]["sha256"] = sha256_bytes(fbytes)
    manifest["forest"]["bytes"] = len(fbytes)
    return {"manifest": manifest, "forest": forest, "forest_bytes": fbytes}


def write_fixture(bundle: dict) -> Path:
    directory = E / "models/bundles/fixtures" / bundle["manifest"]["bundle_id"]
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "forest.json").write_bytes(bundle["forest_bytes"])
    mbytes = json_bytes(bundle["manifest"])
    (directory / "manifest.json").write_bytes(mbytes)
    (directory / "manifest.sha256").write_text(
        f"{sha256_bytes(mbytes)}  manifest.json\n", encoding="utf-8"
    )
    return directory


def main() -> int:
    f1 = build_fixture(
        "a17_fixed_tree_fixture_v1",
        fixed_tree_forest(),
        ["x", "y"],
        ["fixture_unit", "fixture_unit"],
        "3-tree 3-class fixture: x<=1.0 / y<=-2.0 threshold equality, float32-adjacent values, "
        "multi-tree averaging and class-order argmax. Not a trained model.",
    )
    f2 = build_fixture(
        "a17_tie_fixture_v1",
        tie_forest(),
        ["x"],
        ["fixture_unit"],
        "2-tree 2-class fixture: x<=1.0 gives exact [0.5,0.5] tie -> first class in class_order; "
        "x>1 gives [1,0]. Not a trained model.",
    )
    for b in (f1, f2):
        print("wrote", write_fixture(b))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
