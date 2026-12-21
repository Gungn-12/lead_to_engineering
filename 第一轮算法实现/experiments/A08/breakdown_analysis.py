#!/usr/bin/env python3
"""按受试者/按动作拆分 A08 历史与因果候选指标（最终口径统一用 A03 match_events）。"""
from __future__ import annotations
import csv, json, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from smartmuscle.detection import load_or_build_dataset
from evaluation import match_events

OUT = ROOT / "experiments" / "A08"


def main():
    ds = load_or_build_dataset()
    meta = {s.session_id: (s.subject, s.exercise) for s in ds.sessions}
    refs_by_sid = {s.session_id: list(s.events) for s in ds.sessions}
    # group prediction intervals by (profile, mode, session_id)
    preds = defaultdict(list)
    for fn in ("historical_predictions.csv", "causal_predictions.csv"):
        with (OUT / fn).open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                key = (r["profile"], r["mode"], r["session_id"])
                preds[key].append({
                    "prediction_id": f"{r['profile']}:{r['mode']}:{r['session_id']}:{r['pred_index']}",
                    "start_ms": float(r["start_ms"]), "end_ms": float(r["end_ms"]),
                })
    rows = []
    agg = defaultdict(lambda: {"n_ref":0,"n_pred":0,"start_tp":0,"start_fp":0,"start_fn":0,
                               "double_boundary_tp":0,"double_boundary_fp":0,"double_boundary_fn":0,
                               "n_pred_rejected":0,"n_pred_raw":0})
    for (profile, mode, sid), ps in preds.items():
        refs = refs_by_sid[sid]
        m = match_events(refs, ps, require_class=False)
        c = m.counts
        subj, ex = meta[sid]
        for gt, gv in (("subject", subj), ("exercise", ex)):
            a = agg[(profile, mode, gt, gv)]
            for k in ("n_ref","n_pred","start_tp","start_fp","start_fn","double_boundary_tp",
                      "double_boundary_fp","double_boundary_fn","n_pred_rejected","n_pred_raw"):
                a[k] += int(c.get(k,0) or 0)
    for (profile, mode, gt, gv), a in sorted(agg.items()):
        nref, npred = a["n_ref"], a["n_pred"]; den = nref + npred
        rows.append({
            "profile": profile, "mode": mode, "group_type": gt, "group_value": gv,
            **a,
            "start_f1": (2*a["start_tp"]/den) if den else None,
            "double_boundary_f1": (2*a["double_boundary_tp"]/den) if den else None,
            "start_coverage": (a["start_tp"]/nref) if nref else None,
            "double_boundary_coverage": (a["double_boundary_tp"]/nref) if nref else None,
            "rejection_rate": (a["n_pred_rejected"]/a["n_pred_raw"]) if a["n_pred_raw"] else None,
        })
    cols = ["profile","mode","group_type","group_value","n_ref","n_pred","n_pred_raw","n_pred_rejected",
            "start_tp","start_fp","start_fn","double_boundary_tp","double_boundary_fp","double_boundary_fn",
            "start_f1","double_boundary_f1","start_coverage","double_boundary_coverage","rejection_rate"]
    with (OUT/"breakdown_metrics.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols); w.writeheader(); w.writerows(rows)
    # main 3-way per-subject/exercise JSON for quick reading
    main = [r for r in rows if r["group_type"] in ("subject","exercise")]
    out = {"schema_version":"a08.breakdown_metrics.v1",
           "profiles": sorted({r["profile"] for r in rows}),
           "modes": sorted({r["mode"] for r in rows}),
           "groups": main,
           "note": "same candidate set as *_predictions.csv; A03 match_events start/end tolerance 500ms, require_class=False; A08 candidates not rejected (n_pred_rejected=0)"}
    (OUT/"breakdown_metrics.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("rows", len(rows), "breakdown written")
    # show main three-way exercise summary
    for r in rows:
        if r["profile"] == "causal_streaming" and r["group_type"]=="exercise" and r["group_value"]:
            # mode groups also have same group_type; only rows with group_value != mode names are exercise
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
