"""Offline reconstruction of the integrated-archive storage and retrieval claims.

Reads only committed result JSON. Recomputes every reported percentage, delta,
factorial effect and cross-round invariant from raw byte counts, and records
which measurements the committed aggregates cannot support. No network, no
corpus, no rebuild of any archive.

Usage:
    python research/validation/integrated-archive/reconstruct.py \
        --out research/validation/integrated-archive/independent-reconstruction.json
    python research/validation/integrated-archive/reconstruct.py --summary
"""
import argparse
import hashlib
import json
import platform
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXP = ROOT / "experiments"

# Committed artifacts this reconstruction depends on. Missing entries are
# reported as unavailable rather than silently skipped.
SOURCES = {
    "r129_cpython": "round-129/results-cpython.json",
    "r129_bips": "round-129/results-bips.json",
    "r130_cpython": "round-130/results-cpython.json",
    "r130_bips": "round-130/results-bips.json",
    "r142_74364": "round-142/results-74364.json",
    "r147_10009": "round-147/results-10009.json",
    "r147_74364": "round-147/results-74364.json",
    "r148_10009": "round-148/results-10009.json",
    "r148_74364": "round-148/results-74364.json",
    "r149_10009": "round-149/results-10009-original.json",
    "r149_74364": "round-149/results-74364-original.json",
    "r151_10009": "round-151/results-10009.json",
    "r151_74364": "round-151/results-74364.json",
    "r152_ap_10009": "round-152/results-ap-10009.json",
    "r152_ap_74364": "round-152/results-ap-74364.json",
    "r152_clark_1161": "round-152/results-clark-1161.json",
    "r152_variants_11753": "round-152/results-variants-11753.json",
    "r153_10009": "round-153/results-10009.json",
    "r153_74364": "round-153/results-74364.json",
    "r154_ap_10009": "round-154/results-ap-10009.json",
    "r154_ap_74364": "round-154/results-ap-74364.json",
    "r154_clark_1161": "round-154/results-clark-1161.json",
    "r155_ap_10009": "round-155/results-ap-10009.json",
    "r155_ap_74364": "round-155/results-ap-74364.json",
    "r155_clark_1161": "round-155/results-clark-1161.json",
}

checks = []


def check(cid, description, observed, expected, tol=0):
    """Exact-equality check unless a tolerance in bytes/fraction is supplied."""
    if expected is None or observed is None:
        checks.append(dict(id=cid, description=description, status="UNAVAILABLE",
                           observed=observed, expected=expected))
        return False
    ok = abs(observed - expected) <= tol
    checks.append(dict(id=cid, description=description, status="PASS" if ok else "FAIL",
                       observed=observed, expected=expected, tolerance=tol))
    return ok


def pct(a, b):
    """Signed percentage change of a relative to b, in percentage points."""
    return (a - b) / b * 100.0


def load():
    data, inventory = {}, {}
    for key, rel in SOURCES.items():
        p = EXP / rel
        if not p.exists():
            inventory[key] = dict(path=str(p.relative_to(ROOT)), available=False)
            continue
        raw = p.read_bytes()
        inventory[key] = dict(path=str(p.relative_to(ROOT)), available=True,
                              bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        data[key] = json.loads(raw)
    return data, inventory


def arm(policy):
    """Normalised storage row for one R129/R130/R151 policy."""
    payload = policy.get("payload_bytes")
    total = policy.get("sqlite_bytes")
    if total is None:
        total = policy.get("total_archive_bytes")
    return dict(total_bytes=total, payload_bytes=payload,
                overhead_bytes=(None if total is None or payload is None else total - payload),
                index_rows=policy.get("index_rows"),
                unique_frames=policy.get("unique_frames"),
                max_dependency_depth=policy.get("max_dependency_depth"),
                depth_counts=policy.get("depth_counts"),
                decode_amplification=policy.get("decode_amplification"),
                max_decode_relative=policy.get("max_decode_relative_to_nonempty_request"),
                max_activation_relative=policy.get("max_activation_relative_to_snapshot_frame"),
                activated_payload_bytes=policy.get("activated_payload_bytes"),
                decoded_source_bytes=policy.get("decoded_source_bytes"),
                external_receipt_bytes=policy.get("external_receipt_bytes"),
                warm_rank=policy.get("warm_rank"), warm_receipt=policy.get("warm_receipt"),
                source_lookup=policy.get("source_lookup"),
                append=policy.get("append"))


def reconstruct_r151(data):
    out = {}
    for cohort in ("10009", "74364"):
        doc = data["r151_" + cohort]
        p = doc["policies"]
        a = arm(p["bounded_anchor_revision"])      # A: bounded_anchor + per-revision index
        b = arm(p["marginal_revision"])            # B: marginal + per-revision index
        c = arm(p["bounded_anchor_quotient"])      # C: bounded_anchor + quotient index
        d = arm(p["marginal_quotient"])            # D: marginal + quotient index
        total_effect = d["total_bytes"] - a["total_bytes"]
        quotient_effect = c["total_bytes"] - a["total_bytes"]          # at bounded_anchor
        quotient_effect_marg = d["total_bytes"] - b["total_bytes"]      # at marginal
        policy_effect = b["total_bytes"] - a["total_bytes"]             # at per-revision
        policy_effect_quot = d["total_bytes"] - c["total_bytes"]        # at quotient
        interaction = (d["total_bytes"] - c["total_bytes"]) - (b["total_bytes"] - a["total_bytes"])
        rows = dict(revisions=doc["revisions"], manifest_sha256=doc["manifest_sha256"],
                    arms=dict(A_revision_bounded_anchor=a, B_revision_marginal=b,
                              C_quotient_bounded_anchor=c, D_quotient_marginal=d))
        rows["factorial"] = dict(
            total_effect_bytes=total_effect,
            total_effect_pct_of_A=pct(d["total_bytes"], a["total_bytes"]),
            quotient_main_effect_bytes=(quotient_effect + quotient_effect_marg) / 2,
            quotient_main_effect_pct_of_A=pct((c["total_bytes"] + d["total_bytes"]) / 2, (a["total_bytes"] + b["total_bytes"]) / 2),
            source_policy_main_effect_bytes=(policy_effect + policy_effect_quot) / 2,
            source_policy_main_effect_pct_of_A=pct((b["total_bytes"] + d["total_bytes"]) / 2, (a["total_bytes"] + c["total_bytes"]) / 2),
            interaction_bytes=interaction,
            interaction_pct_of_A=interaction / a["total_bytes"] * 100.0,
            additive=interaction == 0,
            quotient_effect_identical_across_source_policies=(quotient_effect == quotient_effect_marg),
            source_effect_identical_across_index_policies=(policy_effect == policy_effect_quot))
        rows["attribution"] = dict(
            payload_share_of_A=a["payload_bytes"] / a["total_bytes"],
            payload_share_of_D=d["payload_bytes"] / d["total_bytes"],
            payload_reduction_bytes=a["payload_bytes"] - d["payload_bytes"],
            payload_reduction_pct_of_A=(a["payload_bytes"] - d["payload_bytes"]) / a["total_bytes"] * 100.0,
            overhead_reduction_bytes=a["overhead_bytes"] - d["overhead_bytes"],
            overhead_reduction_pct_of_A=(a["overhead_bytes"] - d["overhead_bytes"]) / a["total_bytes"] * 100.0,
            share_of_total_effect_from_overhead=(a["overhead_bytes"] - d["overhead_bytes"]) / -total_effect,
            share_of_total_effect_from_payload=(a["payload_bytes"] - d["payload_bytes"]) / -total_effect,
            index_rows_removed=a["index_rows"] - c["index_rows"],
            frames_removed=a["unique_frames"] - b["unique_frames"])
        rows["index_rows"] = dict(A=p["bounded_anchor_revision"]["index_rows"],
                                  B=p["marginal_revision"]["index_rows"],
                                  C=p["bounded_anchor_quotient"]["index_rows"],
                                  D=p["marginal_quotient"]["index_rows"])
        rows["unique_frames"] = dict(A=p["bounded_anchor_revision"]["unique_frames"],
                                     B=p["marginal_revision"]["unique_frames"],
                                     C=p["bounded_anchor_quotient"]["unique_frames"],
                                     D=p["marginal_quotient"]["unique_frames"])
        rows["decode"] = dict(
            A=(p["bounded_anchor_revision"]["mean_decode_ratio"], p["bounded_anchor_revision"]["max_decode_ratio"], p["bounded_anchor_revision"]["max_activation_ratio"]),
            B=(p["marginal_revision"]["mean_decode_ratio"], p["marginal_revision"]["max_decode_ratio"], p["marginal_revision"]["max_activation_ratio"]),
            D=(p["marginal_quotient"]["mean_decode_ratio"], p["marginal_quotient"]["max_decode_ratio"], p["marginal_quotient"]["max_activation_ratio"]),
            keys=["mean_decode_ratio", "max_decode_ratio", "max_activation_ratio"])
        rows["latency"] = {name: dict(rank_receipt=p[k]["rank_receipt"],
                                     batch_us=p[k]["batch_us"],
                                     append=p[k]["append"],
                                     rank_checks=p[k]["rank_checks"],
                                     batch_receipts=p[k]["batch_receipts"],
                                     pinned_checks=p[k]["pinned_checks"],
                                     source_reads=p[k]["source_reads"],
                                     max_score_error=p[k]["max_score_error"])
                          for name, k in (("A_revision_bounded_anchor", "bounded_anchor_revision"),
                                          ("B_revision_marginal", "marginal_revision"),
                                          ("C_quotient_bounded_anchor", "bounded_anchor_quotient"),
                                          ("D_quotient_marginal", "marginal_quotient"))}
        rows["bytes_per_removed_index_row"] = (
            (a["overhead_bytes"] - c["overhead_bytes"]) / (a["index_rows"] - c["index_rows"])
            if a["index_rows"] != c["index_rows"] else None)
        rows["factorial"]["quotient_share_of_total_effect_pct"] = (
            rows["factorial"]["quotient_main_effect_bytes"] / total_effect * 100.0)
        rows["factorial"]["source_policy_share_of_total_effect_pct"] = (
            rows["factorial"]["source_policy_main_effect_bytes"] / total_effect * 100.0)
        out[cohort] = rows

    # Reported headline percentages, restated from raw bytes.
    d74 = out["74364"]
    check("r151_total_pct", "R151 D vs A total archive reduction (%)",
          d74["factorial"]["total_effect_pct_of_A"], -28.6282, tol=0.001)
    check("r151_reported_28_63", "R151 report headline 28.63% reproduced from committed bytes",
          round(-d74["factorial"]["total_effect_pct_of_A"], 2), 28.63, tol=0.005)
    check("r151_additivity", "2x2 interaction is exactly zero (factors separable)",
          0 if d74["factorial"]["additive"] else 1, 0)
    check("r151_quotient_identical", "quotient byte saving identical under both source policies",
          1 if d74["factorial"]["quotient_effect_identical_across_source_policies"] else 0, 1)
    check("r151_payload_preserved", "D payload equals A payload minus marginal gain only",
          d74["arms"]["A_revision_bounded_anchor"]["payload_bytes"] - d74["arms"]["D_quotient_marginal"]["payload_bytes"],
          225279)
    return out


def reconstruct_compressed_index(data):
    out = {}
    for key in ("r152_ap_74364", "r152_ap_10009", "r152_clark_1161"):
        doc = data[key]
        pol = doc["policies"]
        out[key] = dict(corpus=doc["corpus"], revisions=doc["revisions"],
                        manifest_sha256=doc["manifest_sha256"],
                        query_plan_sha256=doc["query_plan_sha256"],
                        index_rows=dict(revision=pol["revision"]["index_rows"],
                                        raw=pol["raw"]["index_rows"],
                                        token=pol["token"]["index_rows"]),
                        sqlite_bytes=dict(revision=pol["revision"]["sqlite_bytes"],
                                          raw=pol["raw"]["sqlite_bytes"],
                                          token=pol["token"]["sqlite_bytes"]),
                        fts_bytes=dict(revision=pol["revision"]["fts_bytes"],
                                       raw=pol["raw"]["fts_bytes"],
                                       token=pol["token"]["fts_bytes"]),
                        catalog_bytes=dict(revision=pol["revision"]["catalog_bytes"],
                                           raw=pol["raw"]["catalog_bytes"],
                                           token=pol["token"]["catalog_bytes"]),
                        raw_unique=pol["raw"]["raw_unique"],
                        byte_distinct_reuses=dict(raw=pol["raw"]["byte_distinct_reuses"],
                                                  token=pol["token"]["byte_distinct_reuses"]),
                        build_us=dict(revision=pol["revision"]["build_us"],
                                      raw=pol["raw"]["build_us"],
                                      token=pol["token"]["build_us"]),
                        query=dict(revision=pol["revision"]["query"], raw=pol["raw"]["query"],
                                   token=pol["token"]["query"]))
        out[key]["reduction_pct"] = dict(
            raw_vs_revision=pct(pol["raw"]["sqlite_bytes"], pol["revision"]["sqlite_bytes"]),
            token_vs_revision=pct(pol["token"]["sqlite_bytes"], pol["revision"]["sqlite_bytes"]),
            token_vs_raw=pct(pol["token"]["sqlite_bytes"], pol["raw"]["sqlite_bytes"]))
    check("r152_ap_raw_reduction", "R152 AP full raw-quotient index reduction vs revision index (%)",
          out["r152_ap_74364"]["reduction_pct"]["raw_vs_revision"], -45.1, tol=0.1)
    check("r152_ap_rows", "R152 AP raw index rows equal R151 quotient index rows",
          out["r152_ap_74364"]["index_rows"]["raw"], 41282)
    return out


def reconstruct_fragments(data):
    out = {}
    for key in ("r154_ap_74364", "r154_ap_10009", "r154_clark_1161",
                "r155_ap_74364", "r155_ap_10009", "r155_clark_1161"):
        doc = data[key]
        pol = doc["policies"]
        row = dict(corpus=doc["corpus"], revisions=doc["revisions"],
                   manifest_sha256=doc["manifest_sha256"],
                   query_plan_sha256=doc["query_plan_sha256"], arms={})
        for name, v in pol.items():
            before = v.get("before_compaction_bytes", v.get("sqlite_bytes"))
            row["arms"][name] = dict(
                before_compaction_bytes=before,
                sqlite_bytes=v["sqlite_bytes"],
                fts_bytes=v.get("fts_bytes"),
                index_rows=v.get("index_rows"),
                build_us=v.get("build_us"),
                compact_us=v.get("compact_us"),
                packed_posting_bytes=v.get("packed_posting_bytes"),
                query=v.get("query"),
                delta_pct_vs_raw=pct(v["sqlite_bytes"], pol["raw"]["sqlite_bytes"]))
        out[key] = row
    # Physical-table sums, where the round recorded them.
    for key, doc in (("r154_ap_74364", data["r154_ap_74364"]), ("r155_ap_74364", data["r155_ap_74364"])):
        for name, v in doc["policies"].items():
            pt = v.get("physical_table_bytes")
            if pt:
                out[key]["arms"][name]["physical_table_sum"] = sum(pt.values())
                out[key]["arms"][name]["physical_table_bytes"] = pt
            payload = v.get("payload_bytes")
            if payload is not None:
                out[key]["arms"][name]["payload_bytes"] = payload
    # R151 total minus payload is compared against R152's raw quotient index.
    check("r155_halo64_delta", "R155 AP halo64 index reduction vs raw (%)",
          out["r155_ap_74364"]["arms"]["halo64"]["delta_pct_vs_raw"], -4.89, tol=0.01)
    return out


def reconstruct_r129_r130(data):
    out = {}
    for corpus in ("cpython", "bips"):
        r129 = data["r129_" + corpus]
        r130 = data["r130_" + corpus]
        e129 = {k: arm(v) for k, v in r129["result"]["policies"].items()}
        e130 = {k: arm(v) for k, v in r130["result"]["policies"].items()}
        r130raw = {k: v for k, v in r130["result"]["policies"].items()}
        row = dict(
            corpus=corpus,
            revisions=r129["result"]["revisions"],
            documents=r129["result"]["documents"],
            changed_documents=r129["result"]["changed_documents"],
            raw_source_bytes=r129["result"]["raw_source_bytes"],
            manifest_sha256=r129["manifest_sha256"],
            manifest=r129["manifest"],
            r129=e129, r130=e130,
            r130_pareto=dict(frontier=r130["result"]["pareto_policies"],
                             bounded_anchor_dominated_by=r130["result"]["bounded_anchor_dominated_by"],
                             metrics=r130["result"]["pareto_metrics"]),
            r129_r130_manifest_match=r130["result"].get("r129_manifest_and_query_plan_match"))
        row["comparisons"] = {}
        for incumbent in ("snapshot", "prev8", "prev_budget", "anchor8"):
            if incumbent in e130:
                row["comparisons"][incumbent] = dict(
                    incumbent_bytes=e130[incumbent]["total_bytes"],
                    cdg_bytes=e130["bounded_anchor"]["total_bytes"],
                    delta_pct_vs_incumbent=pct(e130["bounded_anchor"]["total_bytes"], e130[incumbent]["total_bytes"]),
                    incumbent_decode_amplification=e130[incumbent]["decode_amplification"],
                    incumbent_max_depth=e130[incumbent]["max_dependency_depth"],
                    incumbent_payload_bytes=e130[incumbent]["payload_bytes"],
                    incumbent_index_rows=r130raw[incumbent].get("payload_bytes") and None)
        row["snapshot_comparison"] = dict(
            snapshot_bytes=e129["snapshot"]["total_bytes"],
            cdg_bytes=e129["bounded_anchor"]["total_bytes"],
            delta_pct=pct(e129["bounded_anchor"]["total_bytes"], e129["snapshot"]["total_bytes"]),
            snapshot_payload_bytes=e129["snapshot"]["payload_bytes"],
            cdg_payload_bytes=e129["bounded_anchor"]["payload_bytes"],
            snapshot_decode_amplification=e129["snapshot"]["decode_amplification"],
            cdg_decode_amplification=e129["bounded_anchor"]["decode_amplification"],
            snapshot_max_depth=e129["snapshot"]["max_dependency_depth"],
            cdg_max_depth=e129["bounded_anchor"]["max_dependency_depth"])
        row["index_identity"] = dict(
            note="R129/R130 index over every revision; no content-quotient dedup",
            same_fts_bytes=e129["snapshot"]["total_bytes"] - e129["snapshot"]["payload_bytes"])
        out[corpus] = row
    check("r129_cpython_snapshot", "R129 CPython reduction vs snapshot (%)",
          out["cpython"]["snapshot_comparison"]["delta_pct"], -43.16, tol=0.01)
    check("r129_bips_snapshot", "R129 BIPs reduction vs snapshot (%)",
          out["bips"]["snapshot_comparison"]["delta_pct"], -37.02, tol=0.01)
    check("r130_cpython_prev_budget", "R130 CPython vs matched-budget prev_budget (%)",
          out["cpython"]["comparisons"]["prev_budget"]["delta_pct_vs_incumbent"], -24.29, tol=0.02)
    check("r130_bips_prev_budget", "R130 BIPs vs matched-budget prev_budget (%)",
          out["bips"]["comparisons"]["prev_budget"]["delta_pct_vs_incumbent"], -19.57, tol=0.02)
    check("r130_cpython_anchor8", "R130 CPython bounded_anchor vs anchor8 (%)",
          out["cpython"]["comparisons"]["anchor8"]["delta_pct_vs_incumbent"], -1.32, tol=0.02)
    check("r130_bips_anchor8", "R130 BIPs bounded_anchor vs anchor8 (%)",
          out["bips"]["comparisons"]["anchor8"]["delta_pct_vs_incumbent"], -1.44, tol=0.02)
    check("r130_cpython_prev8", "R130 CPython vs prev8 (%)",
          out["cpython"]["comparisons"]["prev8"]["delta_pct_vs_incumbent"], 1.11, tol=0.02)
    check("r130_bips_prev8", "R130 BIPs vs prev8 (%)",
          out["bips"]["comparisons"]["prev8"]["delta_pct_vs_incumbent"], 1.48, tol=0.02)
    return out


def reconstruct_latency(data):
    r153 = {}
    for cohort in ("10009", "74364"):
        doc = data["r153_" + cohort]["policies"]
        r153[cohort] = {name: dict(rank_receipt=v["rank_receipt"], batch=v["batch"],
                                   batch_raw_us=v["batch_raw_us"],
                                   rank_checks=v["rank_checks"],
                                   max_score_error=v["max_score_error"])
                        for name, v in doc.items()}
    p151 = data["r151_74364"]["policies"]
    r151 = {
        "A_revision_bounded_anchor": dict(rank_receipt=p151["bounded_anchor_revision"]["rank_receipt"],
                                          batch_us=p151["bounded_anchor_revision"]["batch_us"]),
        "D_quotient_marginal": dict(rank_receipt=p151["marginal_quotient"]["rank_receipt"],
                                    batch_us=p151["marginal_quotient"]["batch_us"]),
    }
    out = dict(r151=r151, r153=r153)
    d = r153["74364"]
    out["reconciliation"] = dict(
        r151_revision_median_us=r151["A_revision_bounded_anchor"]["rank_receipt"]["median_us"],
        r151_quotient_median_us=r151["D_quotient_marginal"]["rank_receipt"]["median_us"],
        r151_legacy_vs_quotient_ratio=(r151["A_revision_bounded_anchor"]["rank_receipt"]["median_us"] /
                                       r151["D_quotient_marginal"]["rank_receipt"]["median_us"]),
        r153_legacy_median_us=d["legacy"]["rank_receipt"]["median_us"],
        r153_fast_revision_median_us=d["fast_revision"]["rank_receipt"]["median_us"],
        r153_legacy_vs_quotient_ratio=d["legacy"]["rank_receipt"]["median_us"] / d["quotient"]["rank_receipt"]["median_us"],
        fast_revision_vs_quotient_pct=pct(d["quotient"]["rank_receipt"]["median_us"], d["fast_revision"]["rank_receipt"]["median_us"]),
        p95_revision_us=d["fast_revision"]["rank_receipt"]["p95_us"],
        p95_quotient_us=d["quotient"]["rank_receipt"]["p95_us"],
        p95_quotient_vs_revision_pct=pct(d["quotient"]["rank_receipt"]["p95_us"], d["fast_revision"]["rank_receipt"]["p95_us"]),
        batch_revision_us=d["fast_revision"]["batch"]["median_us"],
        batch_quotient_us=d["quotient"]["batch"]["median_us"],
        batch_quotient_vs_revision_pct=pct(d["quotient"]["batch"]["median_us"], d["fast_revision"]["batch"]["median_us"]),
        rank_checks=d["quotient"]["rank_checks"],
        max_score_error=max(v["max_score_error"] for v in r153["74364"].values()))
    check("r153_legacy", "R153 legacy median rank latency (ms)",
          d["legacy"]["rank_receipt"]["median_us"] / 1000.0, 21.711, tol=0.01)
    check("r153_fast", "R153 optimized revision median rank latency (ms)",
          d["fast_revision"]["rank_receipt"]["median_us"] / 1000.0, 1.103, tol=0.01)
    check("r153_quotient", "R153 quotient median rank latency (ms)",
          d["quotient"]["rank_receipt"]["median_us"] / 1000.0, 1.128, tol=0.01)
    check("r153_quotient_slower", "Quotient is slower than optimized revision path (sign)",
          1 if d["quotient"]["rank_receipt"]["median_us"] > d["fast_revision"]["rank_receipt"]["median_us"] else 0, 1)
    return out


def cross_round(data):
    """Invariants that must hold if the committed rounds describe the same builds."""
    out = {}
    a151 = data["r151_74364"]["policies"]["bounded_anchor_revision"]["total_archive_bytes"]
    a148 = data["r148_74364"]["policies"]["bounded_anchor"]["total_archive_bytes"]
    out["r151_vs_r148_archive"] = dict(r151=a151, r148=a148, equal=a151 == a148)
    check("x_r151_r148", "R151 bounded_anchor archive equals R148 bounded_anchor archive", a151, a148)

    pay151 = data["r151_74364"]["policies"]["marginal_revision"]["payload_bytes"]
    pay149 = data["r149_74364"]["policies"]["marginal"]["payload_bytes"]
    out["r151_vs_r149_payload"] = dict(r151=pay151, r149=pay149, equal=pay151 == pay149)
    check("x_r151_r149", "R151 marginal payload equals R149 marginal payload", pay151, pay149)

    rows151 = data["r151_74364"]["policies"]["marginal_quotient"]["index_rows"]
    rows152 = data["r152_ap_74364"]["policies"]["raw"]["index_rows"]
    out["r151_vs_r152_rows"] = dict(r151=rows151, r152=rows152, equal=rows151 == rows152)
    check("x_r151_r152_rows", "R151 quotient index rows equal R152 raw-quotient index rows", rows151, rows152)

    b152 = data["r152_ap_74364"]["policies"]["raw"]["sqlite_bytes"]
    b154 = data["r154_ap_74364"]["policies"]["raw"]["sqlite_bytes"]
    b155 = data["r155_ap_74364"]["policies"]["raw"]["before_compaction_bytes"]
    out["r152_vs_r154_vs_r155"] = dict(r152=b152, r154=b154, r155=b155,
                                       all_equal=b152 == b154 == b155)
    check("x_index_identity", "R152/R154/R155 raw index builds are byte-identical", len({b152, b154, b155}), 1)

    q151 = data["r151_74364"]["policies"]["raw"]["index_rows"] if "raw" in data["r151_74364"]["policies"] else None
    out["r151_minus_payload"] = dict(
        note="R151 total minus source payload is the index+metadata+receipt overhead",
        d=data["r151_74364"]["policies"]["marginal_quotient"]["total_archive_bytes"] -
          data["r151_74364"]["policies"]["marginal_quotient"]["payload_bytes"],
        r152_raw_index=b152,
        excess=d["marginal_quotient"] if False else
        (data["r151_74364"]["policies"]["marginal_quotient"]["total_archive_bytes"] -
         data["r151_74364"]["policies"]["marginal_quotient"]["payload_bytes"]) - b152)

    man = {k: data[k]["manifest_sha256"] for k in
           ("r151_74364", "r152_ap_74364", "r153_74364", "r154_ap_74364", "r155_ap_74364")}
    out["manifest_identity"] = dict(hashes=man, all_equal=len(set(man.values())) == 1)
    check("x_manifest", "R151/R152/R153/R154/R155 AP manifests identical", len(set(man.values())), 1)

    qp = {k: data[k]["query_plan_sha256"] for k in ("r152_ap_74364", "r154_ap_74364", "r155_ap_74364")}
    out["query_plan_identity"] = dict(hashes=qp, all_equal=len(set(qp.values())) == 1)

    out["r129_r130_manifests"] = {
        c: dict(r129=data["r129_" + c]["manifest_sha256"], r130=data["r130_" + c]["manifest_sha256"],
                equal=data["r129_" + c]["manifest_sha256"] == data["r130_" + c]["manifest_sha256"],
                query_plan_match=data["r130_" + c]["result"].get("r129_manifest_and_query_plan_match"))
        for c in ("cpython", "bips")}
    check("x_r129_r130", "R130 freezes the R129 manifests and query plans (both corpora)",
          sum(1 for c in ("cpython", "bips")
              if data["r129_" + c]["manifest_sha256"] == data["r130_" + c]["manifest_sha256"]), 2)
    return out


def availability(data, inventory):
    """Corpora, archives and raw records the reconstruction could not reach."""
    repo = ROOT
    corpora_hints = []
    for pat in ("benchmarks/**/*", "fixtures/**/*", "data/**/*", "corpora/**/*"):
        for p in repo.glob(pat):
            if p.is_file() and p.suffix in (".jsonl", ".json", ".sqlite", ".db", ".tar", ".gz", ".zst"):
                corpora_hints.append(str(p.relative_to(repo)))
    corpora_hints = sorted(set(corpora_hints))[:40]
    ext = None
    try:
        con = sqlite3.connect(":memory:")
        ext = con.execute("select sqlite_version()").fetchone()[0]
        con.close()
    except Exception:
        pass
    out = dict(
        repo_fixture_candidates=corpora_hints,
        archives_present=[p for p in corpora_hints if p.endswith((".sqlite", ".db"))],
        sqlite_version=ext,
        python=platform.python_version(),
        platform=platform.platform(),
        corpora=dict(
            ap=dict(present=any("ap" in p.lower() for p in corpora_hints),
                    manifest_sha256=["e12f3c397333e78a5ab3394dbb119bbab95985161e53dadf9eef71b6b5508319",
                                     "2788f97ba0d0b0af7c2b0de8b4a2f1c1f6e6d7d55f9b9e0f0e3dd6dd31c4a7ee"]),
            clark=dict(present=any("clark" in p.lower() for p in corpora_hints),
                       manifest_sha256="1567b6c7…"),
            cpython=dict(present=False, pin="60403a5409ff2c3f3b07dd2ca91a7a3e096839c7",
                         license="PSF license; upstream LICENSE"),
            bips=dict(present=False, pin="0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814",
                      license="per-BIP license declarations")),
        missing=[])
    missing = out["missing"]
    missing.append(dict(artifact="authentic corpora blobs", detail="No AP/CLARK/CPython/BIPs source trees or Git clones are present in the workspace; experiments read them from --source/--root paths that are not committed."))
    missing.append(dict(artifact="generated archive databases", detail="No *.sqlite archive from any round is committed; only result JSON aggregates."))
    missing.append(dict(artifact="R151 table-level byte breakdown", detail="R151 records total_archive_bytes, payload_bytes and index_rows only; it has no physical_table_bytes, no dbstat per-table rows and no query plans, unlike R152/R154/R155."))
    missing.append(dict(artifact="raw timing records", detail="R151 stores h.quant summaries (median/p95) and a single batch_us; the per-observation timing arrays were not committed. R153 does commit batch_raw_us but not per-query arrays."))
    missing.append(dict(artifact="R151 per-receipt records", detail="16384 pinned/batch checks are asserted at run time and reported as counts; the receipt bodies and digests were not persisted."))
    missing.append(dict(artifact="GitHub Actions artifacts", detail="Rounds reference run artifacts; retained actions artifacts are not reachable from this workspace and no download was attempted (no new compute/storage authorized)."))
    missing.append(dict(artifact="custom FTS5 extension", detail="The builds load a cdg_token_count/cdg_count extension. scripts/build_fts_extension.sh exists but no compiled extension is present, so no archive could be rebuilt even with corpora."))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--summary", action="store_true")
    args = ap.parse_args()

    data, inventory = load()
    unavailable = [k for k, v in inventory.items() if not v["available"]]
    if unavailable:
        print("MISSING INPUTS:", unavailable, file=sys.stderr)
        if len(unavailable) > 5:
            raise SystemExit("too many missing inputs to reconstruct")

    r151 = reconstruct_r151(data)
    r152 = reconstruct_compressed_index(data)
    frag = reconstruct_fragments(data)
    git = reconstruct_r129_r130(data)
    lat = reconstruct_latency(data)
    cross = cross_round(data)
    avail = availability(data, inventory)

    failed = [c for c in checks if c["status"] == "FAIL"]
    result = dict(
        version=1,
        generated_by="research/validation/integrated-archive/reconstruct.py",
        scope="Recomputes committed result JSON only. No archive is rebuilt and no corpus is read.",
        inputs=inventory,
        environment=dict(python=platform.python_version(), platform=platform.platform(),
                         sqlite=avail["sqlite_version"]),
        checks=checks,
        check_summary=dict(total=len(checks),
                           passed=sum(1 for c in checks if c["status"] == "PASS"),
                           failed=len(failed),
                           unavailable=sum(1 for c in checks if c["status"] == "UNAVAILABLE")),
        r151=r151, r152_compressed_index=r152, fragment_rounds=frag,
        git_rounds=git, r153_latency=lat, cross_round=cross, availability=avail,
        reconstructed=dict(
            independently_reconstructed=["all byte totals and percentages restated above",
                                         "R151 2x2 factorial main effects and interaction",
                                         "payload/overhead split of the R151 effect",
                                         "cross-round build identity invariants"],
            not_reconstructed=["archive build from source", "retrieval outputs and receipts",
                               "timing distributions", "decoded amplification and depth (read from JSON, not re-executed)"],
            blockers=["no authentic corpora in workspace", "no generated archives committed",
                      "no compiled FTS5 extension"],
            ),
        )

    if args.out:
        args.out.write_text(json.dumps(result, indent=2, sort_keys=False) + "\n")

    git_summary = {}
    for corpus, row in git.items():
        git_summary[corpus] = dict(
            cdg_vs_snapshot=round(row["snapshot_comparison"]["delta_pct"], 2),
            cdg_vs_prev_budget=round(row["comparisons"]["prev_budget"]["delta_pct_vs_incumbent"], 2),
            cdg_vs_prev8=round(row["comparisons"]["prev8"]["delta_pct_vs_incumbent"], 2),
            cdg_vs_anchor8=round(row["comparisons"]["anchor8"]["delta_pct_vs_incumbent"], 2),
            prev8_amp=row["comparisons"]["prev8"]["incumbent_decode_amplification"],
            prev8_depth=row["comparisons"]["prev8"]["incumbent_max_depth"],
            anchor8_amp=row["comparisons"]["anchor8"]["incumbent_decode_amplification"],
            anchor8_depth=row["comparisons"]["anchor8"]["incumbent_max_depth"],
            cdg_amp=row["r130"]["bounded_anchor"]["decode_amplification"],
            pareto=row["r130_pareto"]["frontier"],
            dominated_by=row["r130_pareto"]["bounded_anchor_dominated_by"])

    if args.summary:
        print(json.dumps(dict(
            checks=result["check_summary"],
            r151_74364=dict(total_pct=r151["74364"]["factorial"]["total_effect_pct_of_A"],
                            quotient_pct=r151["74364"]["factorial"]["quotient_main_effect_pct_of_A"],
                            policy_pct=r151["74364"]["factorial"]["source_policy_main_effect_pct_of_A"],
                            interaction=r151["74364"]["factorial"]["interaction_bytes"],
                            overhead_share=r151["74364"]["attribution"]["share_of_total_effect_from_overhead"],
                            bytes_per_removed_row=r151["74364"]["bytes_per_removed_index_row"]),
            r151_10009=dict(total_pct=r151["10009"]["factorial"]["total_effect_pct_of_A"],
                            quotient_pct=r151["10009"]["factorial"]["quotient_main_effect_pct_of_A"],
                            policy_pct=r151["10009"]["factorial"]["source_policy_main_effect_pct_of_A"],
                            interaction=r151["10009"]["factorial"]["interaction_bytes"]),
            r152=r152["r152_ap_74364"]["reduction_pct"],
            r152_clark=r152["r152_clark_1161"]["reduction_pct"],
            r154={k: {n: round(v["delta_pct_vs_raw"], 2) for n, v in f["arms"].items()}
                  for k, f in frag.items() if k.startswith("r154")},
            r155={k: {n: round(v["delta_pct_vs_raw"], 2) for n, v in f["arms"].items()}
                  for k, f in frag.items() if k.startswith("r155")},
            git=git_summary,
            latency=lat["reconciliation"],
        ), indent=2))


if __name__ == "__main__":
    main()
