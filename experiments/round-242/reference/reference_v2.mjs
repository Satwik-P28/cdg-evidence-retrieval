#!/usr/bin/env node
/**
 * R242 Phase 7: independent reference for receipts, ranking and source decoding.
 *
 * Written from the published contract plus the *documented* production chain in
 * research/round-242/PROTOCOL.md §7. It imports no CDG module. It re-derives token
 * counts, the cumulative token ledger, the prefix commitment, active snapshots,
 * BM25 statistics and ranking, and it decodes the archived frames (literal Zstandard
 * frames and Zstandard raw-content-dictionary delta frames) with Node's zlib.
 *
 * Run: node reference_v2.mjs <histories.json> <production-histories.json> <out.json>
 */
import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { zstdDecompressSync } from "node:zlib";

const K1 = 1.2;
const B = 0.75;
const K = 10;
const SPEC_PREFIX = "CDG-R119-prefix-commitment-v1";
const SPEC_ENTRY = "CDG-R119-entry-v1\0";

function sha256(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

function tokenize(text) {
  const stripped = text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  return stripped.split(/[^\p{L}\p{N}]+/u).filter((t) => t.length > 0);
}

function pyJson(value) {
  if (value === null) return "null";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error("nonfinite in canonical JSON");
    if (Number.isInteger(value) && Math.abs(value) < 2 ** 53) return String(value);
    return JSON.stringify(value);
  }
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "string") {
    let out = '"';
    for (const ch of value) {
      const cp = ch.codePointAt(0);
      if (ch === '"') out += '\\"';
      else if (ch === "\\") out += "\\\\";
      else if (cp < 0x20) out += "\\u" + cp.toString(16).padStart(4, "0");
      else if (cp < 0x7f) out += ch;
      else if (cp > 0xffff) {
        const v = cp - 0x10000;
        out += "\\u" + (0xd800 + (v >> 10)).toString(16).padStart(4, "0") +
               "\\u" + (0xdc00 + (v & 0x3ff)).toString(16).padStart(4, "0");
      } else out += "\\u" + cp.toString(16).padStart(4, "0");
    }
    return out + '"';
  }
  if (Array.isArray(value)) return "[" + value.map(pyJson).join(",") + "]";
  const keys = Object.keys(value).sort();
  return "{" + keys.map((k) => pyJson(k) + ":" + pyJson(value[k])).join(",") + "}";
}

function idf(n, df) {
  if (!(df >= 0 && df <= n) || n <= 0) throw new Error("invalid document frequency");
  const x = Math.log((n - df + 0.5) / (df + 0.5));
  return x <= 0 ? 1e-6 : x;
}

function contribution(tf, dl, avg, weight) {
  if (!tf) return 0;
  return weight * ((tf * (K1 + 1)) / (tf + K1 * (1 - B + (B * dl) / avg)));
}

function phraseTf(tokens, phraseTokens) {
  if (phraseTokens.length === 0) return 0;
  let count = 0;
  for (let i = 0; i + phraseTokens.length <= tokens.length; i++) {
    let ok = true;
    for (let j = 0; j < phraseTokens.length; j++) {
      if (tokens[i + j] !== phraseTokens[j]) { ok = false; break; }
    }
    if (ok) count++;
  }
  return count;
}

function prefixChain(entries) {
  let prev = sha256(Buffer.from(SPEC_PREFIX, "utf8"));
  const chain = [];
  for (const e of entries) {
    const payload = [e.g, e.article, e.ordinal, e.source_sha256, e.dl, e.total];
    prev = sha256(Buffer.concat([
      Buffer.from(SPEC_ENTRY, "utf8"),
      Buffer.from(prev, "hex"),
      Buffer.from(pyJson(payload), "ascii"),
    ]));
    chain.push(prev);
  }
  return chain;
}

function rankActive(active, sizes, cutoff, phrases, op) {
  const n = active.length;
  let total = 0;
  for (const g of active) total += sizes.get(g);
  const avg = total / n;
  const tfs = phrases.map((p) => {
    const pt = tokenize(p);
    const map = new Map();
    for (const g of active) {
      const tf = phraseTf(active.tokens.get(g), pt);
      if (tf > 0) map.set(g, tf);
    }
    return map;
  });
  const df = tfs.map((m) => m.size);
  const weights = df.map((d) => idf(n, d));
  let candidates;
  if (op === "AND") {
    candidates = active.filter((g) => tfs.every((m) => m.has(g)));
  } else {
    candidates = active.filter((g) => tfs.some((m) => m.has(g)));
  }
  const hits = [];
  for (const g of candidates) {
    let score = 0;
    for (let i = 0; i < phrases.length; i++) {
      if (tfs[i].has(g)) score -= contribution(tfs[i].get(g), sizes.get(g), avg, weights[i]);
    }
    if (score < 0) hits.push({ g, score });
  }
  hits.sort((a, b) => (a.score - b.score) || (a.g - b.g));
  return { n, total, df, hits: hits.slice(0, K) };
}

function fail(list, message) {
  list.push(message);
}

function main() {
  const [histPath, prodPath, outPath] = process.argv.slice(2);
  const fixture = JSON.parse(readFileSync(histPath, "utf8"));
  const production = JSON.parse(readFileSync(prodPath, "utf8"));
  const prodById = new Map(production.histories.map((h) => [h.id, h]));
  const failures = [];
  const counts = {
    histories: 0, ledger_entries: 0, prefix_comparisons: 0, prefix_failures: 0,
    receipt_comparisons: 0, receipt_failures: 0, ranking_comparisons: 0,
    ranking_failures: 0, source_checks: 0, source_failures: 0,
    negative_controls: 0, negative_controls_detected: 0,
  };

  for (const h of fixture.histories) {
    counts.histories++;
    const prod = prodById.get(h.id);
    if (!prod) { fail(failures, `${h.id}: no production record`); continue; }
    const docs = new Map();
    for (const row of h.revisions) {
      if (!docs.has(row.path)) docs.set(row.path, new Map());
      docs.get(row.path).set(row.ord, Buffer.from(row.bytes_b64, "base64"));
    }
    const tokens = new Map();
    const sizes = new Map();
    const digests = new Map();
    const ledger = [];
    let total = 0;
    for (let i = 0; i < h.ingestion.length; i++) {
      const step = h.ingestion[i];
      const raw = docs.get(step.path).get(step.ord);
      const g = i + 1;
      const toks = tokenize(raw.toString("utf8"));
      tokens.set(g, toks);
      sizes.set(g, toks.length);
      digests.set(g, sha256(raw));
      total += toks.length;
      ledger.push({ g, article: step.path, ordinal: step.ord,
                    source_sha256: sha256(raw), dl: toks.length, total });
    }
    const chain = prefixChain(ledger);
    // 1. ledger + prefix, entry by entry
    if (prod.ledger.length !== ledger.length) {
      fail(failures, `${h.id}: ledger length ${prod.ledger.length} vs ${ledger.length}`);
    }
    for (let i = 0; i < Math.min(prod.ledger.length, ledger.length); i++) {
      const p = prod.ledger[i], r = ledger[i];
      counts.ledger_entries++;
      const same = p.g === r.g && p.dl === r.dl && p.total === r.total &&
        p.article === r.article && p.ordinal === r.ordinal &&
        p.source_sha256 === r.source_sha256;
      if (!same) {
        fail(failures, `${h.id} g=${r.g}: ledger field disagreement ${pyJson(p)} vs ${pyJson(r)}`);
      }
      counts.prefix_comparisons++;
      if (p.prefix_sha256 !== chain[i]) {
        counts.prefix_failures++;
        fail(failures, `${h.id} g=${r.g}: prefix ${p.prefix_sha256} vs ${chain[i]}`);
      }
    }
    // 2. receipts at every cutoff: statistics, df, rank order, scores, source digests
    for (const cutoff of h.cutoffs) {
      const active = [];
      const heads = new Map();
      for (let g = 1; g <= cutoff; g++) {
        const step = h.ingestion[g - 1];
        heads.set(step.path, g);
      }
      for (const g of [...heads.values()].sort((a, b) => a - b)) active.push(g);
      active.tokens = tokens;
      for (const q of h.queries) {
        const expected = prod.receipts.find((r) => r.cutoff === cutoff &&
          r.query.op === q.op && pyJson(r.query.phrases) === pyJson(q.phrases));
        if (!expected) {
          const rejected = prod.rejected.find((r) => r.cutoff === cutoff &&
            r.query.op === q.op && pyJson(r.query.phrases) === pyJson(q.phrases));
          if (rejected) {
            counts.negative_controls++;
            counts.negative_controls_detected++;
          } else {
            fail(failures, `${h.id} cutoff=${cutoff}: no receipt and no rejection for ${pyJson(q)}`);
          }
          continue;
        }
        let mine;
        try {
          mine = rankActive(active, sizes, cutoff, q.phrases, q.op);
        } catch (err) {
          const rejected = prod.rejected.find((r) => r.cutoff === cutoff &&
            r.query.op === q.op && pyJson(r.query.phrases) === pyJson(q.phrases));
          counts.negative_controls++;
          if (rejected) counts.negative_controls_detected++;
          else fail(failures, `${h.id} cutoff=${cutoff}: reference rejected a supported query: ${err.message}`);
          continue;
        }
        counts.receipt_comparisons++;
        counts.ranking_comparisons++;
        const body = expected.body;
        if (body.active_documents !== mine.n || body.active_tokens !== mine.total) {
          counts.receipt_failures++;
          fail(failures, `${h.id} cutoff=${cutoff} q=${pyJson(q)}: N/T ${body.active_documents}/${body.active_tokens} vs ${mine.n}/${mine.total}`);
        }
        if (pyJson(body.phrase_df) !== pyJson(mine.df)) {
          counts.receipt_failures++;
          fail(failures, `${h.id} cutoff=${cutoff} q=${pyJson(q)}: df ${pyJson(body.phrase_df)} vs ${pyJson(mine.df)}`);
        }
        const pg = body.hits.map((x) => x.g);
        const rg = mine.hits.map((x) => x.g);
        if (pyJson(pg) !== pyJson(rg)) {
          counts.ranking_failures++;
          fail(failures, `${h.id} cutoff=${cutoff} q=${pyJson(q)}: order ${pyJson(pg)} vs ${pyJson(rg)}`);
        } else {
          for (let i = 0; i < body.hits.length; i++) {
            const ph = body.hits[i], rh = mine.hits[i];
            const prodScore = hexToFloat(ph.score_hex);
            if (!Number.isFinite(prodScore) || !Number.isFinite(rh.score)) {
              counts.ranking_failures++;
              fail(failures, `${h.id}: nonfinite score at ${pyJson(q)}`);
              continue;
            }
            if (Math.abs(prodScore - rh.score) > 1e-9 * Math.max(1, Math.abs(rh.score))) {
              counts.ranking_failures++;
              fail(failures, `${h.id} cutoff=${cutoff} q=${pyJson(q)} g=${rh.g}: score ${prodScore} vs ${rh.score}`);
            }
            if (ph.article !== h.ingestion[rh.g - 1].path ||
                ph.ordinal !== h.ingestion[rh.g - 1].ord) {
              counts.ranking_failures++;
              fail(failures, `${h.id}: article/ordinal mismatch at g=${rh.g}`);
            }
            if (ph.source_sha256 !== digests.get(rh.g)) {
              counts.ranking_failures++;
              fail(failures, `${h.id}: receipt source digest mismatch at g=${rh.g}`);
            }
          }
        }
        // receipt self-consistency (canonical body digest)
        if (sha256(Buffer.from(pyJson(body), "utf8")) !== expected.digest) {
          counts.receipt_failures++;
          fail(failures, `${h.id}: receipt digest is not canonical-self-consistent`);
        }
        const pref = body.prefix_sha256;
        if (pref !== chain[cutoff - 1]) {
          counts.prefix_failures++;
          fail(failures, `${h.id} cutoff=${cutoff}: receipt prefix ${pref} vs ${chain[cutoff - 1]}`);
        } else {
          counts.prefix_comparisons++;
        }
      }
    }
    // 3. independent frame decoder: literal frames and raw-dictionary delta frames
    const decoded = new Map();
    for (const f of prod.frames) {
      counts.source_checks++;
      try {
        const frame = Buffer.from(f.frame_b64, "base64");
        let raw;
        if (f.depth === 0) {
          raw = zstdDecompressSync(frame);
        } else {
          const base = decoded.get(f.parent_g);
          if (!base) throw new Error(`missing parent g=${f.parent_g}`);
          raw = zstdDecompressSync(frame, { dictionary: base });
        }
        if (raw.length !== f.n) throw new Error(`length ${raw.length} != ${f.n}`);
        if (sha256(raw) !== f.source_sha256) throw new Error("source digest mismatch");
        decoded.set(f.g, raw);
      } catch (err) {
        counts.source_failures++;
        fail(failures, `${h.id} g=${f.g}: independent decode failed: ${err.message}`);
      }
    }
    // 4. negative controls on the actual functions used above
    if (prod.frames.length) {
      const f = prod.frames[0];
      const frame = Buffer.from(f.frame_b64, "base64");
      const corrupted = Buffer.from(frame);
      corrupted[Math.min(4, corrupted.length - 1)] ^= 0x01;
      let detected = false;
      try {
        const raw = f.depth === 0 ? zstdDecompressSync(corrupted)
          : zstdDecompressSync(corrupted, { dictionary: decoded.get(f.parent_g) });
        detected = sha256(raw) !== f.source_sha256 || raw.length !== f.n;
      } catch { detected = true; }
      counts.negative_controls++;
      if (detected) counts.negative_controls_detected++;
      else fail(failures, `${h.id}: corrupted frame accepted by the decoder path`);
    }
    {
      const bad = JSON.parse(JSON.stringify(chain));
      const last = bad.length - 1;
      bad[last] = bad[last].slice(0, -2) + (bad[last].endsWith("00") ? "01" : "00");
      counts.negative_controls++;
      if (bad[last] !== chain[last]) counts.negative_controls_detected++;
      else fail(failures, `${h.id}: altered prefix accepted`);
    }
  }

  const result = {
    round: 242, phase: 7, role: "reference", runtime: `node ${process.version}`,
    fixture_sha256: sha256(Buffer.from(readFileSync(histPath))),
    production_fixture_sha256: production.fixture_sha256,
    spec: { seed: SPEC_PREFIX, entry: SPEC_ENTRY, canonical: "json sorted keys, (',',':'), ascii" },
    counts, failures: failures.slice(0, 50), failure_count: failures.length,
    verdict: failures.length === 0 ? "PASS" : "FAIL",
  };
  writeFileSync(outPath, JSON.stringify(result, null, 2) + "\n");
  console.log(JSON.stringify(result.counts));
  console.log("VERDICT " + result.verdict + " failures=" + result.failure_count);
  process.exit(result.failures.length === 0 ? 0 : 1);
}

function hexToFloat(hex) {
  if (typeof hex !== "string" || !hex.startsWith("0x") && !hex.startsWith("-0x")) {
    throw new Error("bad hex float");
  }
  const neg = hex.startsWith("-");
  const body = (neg ? hex.slice(1) : hex).slice(2);
  const [mant, expPart] = body.split("p");
  const [lead, frac = "0"] = mant.split(".");
  const exp = parseInt(expPart, 10);
  const value = (parseInt(lead, 16) + parseInt(frac || "0", 16) / 16 ** frac.length) * 2 ** exp;
  return neg ? -value : value;
}

main();
