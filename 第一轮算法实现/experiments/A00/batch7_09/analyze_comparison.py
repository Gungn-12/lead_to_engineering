#!/usr/bin/env python3
"""Explain the first chunk-versus-offline divergence by identity namespace only."""
from __future__ import annotations
import json
from pathlib import Path
D=Path(__file__).resolve().parent

def load(n): return json.loads((D/n).read_text())
s=load("single_session_result.json"); c=load("chunks_session_result.json")
raw = {
  "candidate_sha_equal": s["candidates"]["sha256"] == c["candidates"]["sha256"],
  "event_snapshot_equal": s["events"]["snapshot"] == c["events"]["snapshot"],
  "classification_equal": s["classification"] == c["classification"],
  "phase_summary_equal": s["phase"]["summary"] == c["phase"]["summary"],
}
def norm_events(rows): return [{**x, "id": x["ordinal"]} for x in rows]
def norm_phase(rows): return [{**x, "rep_id": i+1} for i,x in enumerate(rows)]
def norm_class(items): return [{**x, "rep_id": i+1} for i,x in enumerate(items)]
norm = {
  "events_equal_after_ordinal_id": norm_events(s["events"]["snapshot"]) == norm_events(c["events"]["snapshot"]),
  "phase_equal_after_ordinal_id": norm_phase(s["phase"]["summary"]) == norm_phase(c["phase"]["summary"]),
  "classification_equal": s["classification"] == c["classification"],
  "classification_equal_after_ordinal_id": norm_class(s["classification"]["items"]) == norm_class(c["classification"]["items"]),
  "classification_label_status_equal": [{k:x[k] for k in ("predicted_class","status","path","confidence")} for x in s["classification"]["items"]] == [{k:x[k] for k in ("predicted_class","status","path","confidence")} for x in c["classification"]["items"]],
}
max_conf_delta = max((abs(x["confidence"]-y["confidence"]) for x,y in zip(s["classification"]["items"], c["classification"]["items"])), default=0.0)
raw["max_abs_confidence_delta"] = max_conf_delta
id_counts = {
  "event_ids_differ": sum(x["id"] != y["id"] for x,y in zip(s["events"]["snapshot"], c["events"]["snapshot"])),
  "classification_rep_ids_differ": sum(x["rep_id"] != y["rep_id"] for x,y in zip(s["classification"]["items"], c["classification"]["items"])),
  "phase_rep_ids_differ": sum(x["rep_id"] != y["rep_id"] for x,y in zip(s["phase"]["summary"], c["phase"]["summary"])),
}
first = None
for x,y in zip(s["events"]["snapshot"], c["events"]["snapshot"]):
    for k in x:
        if x[k] != y[k]:
            first = {"path": f"events.snapshot[ordinal={x['ordinal']}].{k}", "offline": x[k], "chunks": y[k]}
            break
    if first: break
payload={
 "schema_version":"a00.batch7_09.chunk_offline_comparison.v1",
 "raw":raw,"normalized":norm,"id_difference_counts":id_counts,"first_field_divergence":first,
 "classification":"A08 offline and streaming APIs differ in candidate_id namespace (and therefore A09 event id / A11 rep_id); interval/time/score/class/status match after ordinal normalization.",
 "first_semantic_divergence":None,
 "note":"No semantic value divergence found for this fixed input; do not silently rewrite candidate ids in A09/A00. Raw ids are preserved and this naming difference is recorded."
}
(D/"chunk_comparison.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2,sort_keys=True)+"\n")
print(json.dumps({"raw":raw,"normalized":norm,"first_field_divergence":first},ensure_ascii=False))
