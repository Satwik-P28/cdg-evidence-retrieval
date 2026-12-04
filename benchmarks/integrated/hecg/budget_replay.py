"""Bounded real-corpus budget parity regression."""
import hashlib
import json
import pathlib
import subprocess
import time
import run_suite as suite
import retrieval
from common import json_dump

def main():
    start=time.time_ns()
    corpora=suite.load_families(hotpot_questions=80,musique_questions=60,scifact_queries=100,scifact_documents=1500)
    result=retrieval.run(corpora,quick=True,repetitions=3)
    report={}
    for family,data in result["families"].items():
        if "arms" not in data:
            raise ValueError("missing evaluated family: "+family)
        b,f=(data["arms"][k] for k in ("B_independent","F_adaptive"))
        assert f["n_queries"]>0 and f["n_latency_samples"]==3*f["n_queries"]
        assert f["median_evidence_bytes"]==f["median_policy_bytes"]
        assert f["median_evidence_bytes"]<=data["policy_budgets"]["bytes"]
        report[family]={"n_queries":f["n_queries"],"checked_requests":f["n_latency_samples"],"budget":data["policy_budgets"],
            "B":{k:b[k] for k in ("recall_at_k","complete_evidence_recall","median_latency_ns","median_evidence_bytes","median_decoder_payload_bytes")},
            "F":{k:f[k] for k in ("recall_at_k","complete_evidence_recall","median_latency_ns","median_evidence_bytes","median_decoder_payload_bytes","median_policy_bytes","fallback_fraction")}}
    assert set(report)=={"hotpotqa","musique","scifact"}
    manifest=suite.run_manifest(corpora,quick=True,started_ns=start,arguments={"phase":"retrieval","repetitions":3,"limits":[80,60,100,1500]})
    manifest["finished_ns"]=time.time_ns()
    root=pathlib.Path("evidence/hecg-budget-real")
    root.mkdir(parents=True,exist_ok=True)
    json_dump(root/"results.json",{"manifest":manifest,"result":result,"budget_report":report})
    print(json.dumps({"budget_report":report},sort_keys=True),flush=True)
if __name__=="__main__":main()
