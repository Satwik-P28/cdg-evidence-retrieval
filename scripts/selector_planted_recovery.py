#!/usr/bin/env python3
"""E1 public calibration: five planted cost functions in the R292 grammar.

The known solution is used only by the calibration harness. The search sees
ordinary structural features and score feedback through the existing engine.
The plants are public, synthetic and intentionally solvable; recovery does not
establish blind discovery, novelty or real-world improvement.
"""
import argparse
import gzip
import json
from pathlib import Path
import random
import memoized_selector_search as prior
from selector_learning_ablation import UNIT,FIXED,run,BATCHES,BUDGET,digest

# Each plant is a policy of three positive expressions in the same grammar.
# Keep all five results even if count-only already attains optimum.
def affine(feature,a,b):return ("+",("*",("f",feature),("c",a)),("c",b))
PLANTS=(
    (affine(0,1,1),affine(0,4,2),affine(0,2,8)),
    (affine(0,4,8),affine(0,1,1),affine(0,2,2)),
    (affine(0,2,4),affine(0,4,1),affine(0,1,2)),
    (affine(1,4,2),affine(2,2,8),affine(3,1,1)),
    (affine(4,1,2),affine(5,2,4),affine(6,1,8)),
)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--engine",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();engine=prior.load_engine(a.engine)
    raw=json.loads(gzip.open(engine.BENCH/"bench.json.gz").read())
    dev,failures=engine.build_instances(raw["dev"],UNIT,FIXED)
    assert dev and not failures
    sample=random.Random(20261230).sample(dev,min(128,len(dev)))
    reports=[]
    for i,plant in enumerate(PLANTS):
        # independent direct affine calculation; the evaluator only receives
        # the resulting cost vector, never the planted expression or index.
        instances=[]
        for inst in sample:
            costs=[]
            for k,t in enumerate(plant):
                feature=t[1][1][1];slope=t[1][2][1];offset=t[2][1]
                value=engine.features_for(inst,k)[feature]*slope+offset
                assert value==engine.ev(t,engine.features_for(inst,k)) and value>0
                costs.append(value)
            instances.append({**inst,"costs":costs})
        optimum=engine.evaluate(plant,instances)["mean_regret"]
        assert optimum==1.0
        baseline=engine.baseline(instances,"count_only")
        result=run(engine,instances,20261300+i,True)
        best=result["best"]["metrics"]["mean_regret"]
        assert engine.evaluate(result["best"]["candidate"],instances)==result["best"]["metrics"]
        # Nonpositive available gain is a noninformative plant, counted
        # against the overall screen instead of silently dropping it.
        gain=baseline-optimum
        recovery=(baseline-best)/gain if gain>1e-12 else None
        passed=recovery is not None and recovery>=0.8
        reports.append({"plant":i,"target_policy":plant,"input_sha256":digest(instances),
                        "baseline":baseline,"known_optimum":optimum,"best":best,
                        "gain_recovered":recovery,"passed":passed,"attempts":len(result["rows"]),
                        "curve":result["curve"],"rows":result["rows"]})
    assert all(r["attempts"]==BATCHES*BUDGET for r in reports)
    passed=sum(r["passed"] for r in reports)
    out={"scope":"public planted synthetic calibration on existing dev features; not blind or real discovery",
         "plants":reports,"passed":passed,"total":len(reports),"screen":passed>=3,
         "instances_per_plant":len(sample),"attempts":sum(r["attempts"] for r in reports)}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(out,sort_keys=True,indent=2,allow_nan=False)+"\n")
    print(json.dumps({**out,"plants":[{k:v for k,v in r.items() if k!="rows"} for r in reports]},sort_keys=True))
if __name__=="__main__":main()
