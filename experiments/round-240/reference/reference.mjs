#!/usr/bin/env node
/**
 * R240 Phase 5: independent reference implementation (separate runtime).
 *
 * Written from the documented contract in the manuscript (§3.3 scoring, §3.4
 * receipts) and from SQLite's public interfaces. It deliberately shares no code with
 * the production system: it does not import, copy or port CDG's ranking, ledger,
 * quotient, reconstruction, selection or receipt code, and it is a different language
 * and SQLite build (`node:sqlite`, SQLite 3.53.4) from the production archive
 * (CPython `sqlite3`, SQLite 3.45.1 with a CDG loadable extension).
 *
 * Design differences from production, on purpose:
 *   - active snapshots are materialised as a fresh FTS5 table per cutoff, instead of
 *     validity intervals plus a historical statistics ledger;
 *   - document lengths are read from SQLite's own `%_docsize` shadow table instead of
 *     a chained ledger;
 *   - document frequency is counted by scanning tokenised documents in JavaScript
 *     instead of native interval filtering;
 *   - source bytes live in an ordinary table with no compression and no frames.
 *
 * Shared dependencies, disclosed: SQLite (via Node's built-in binding) and Node's
 * crypto module. Nothing else.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { DatabaseSync } from "node:sqlite";

const K1 = 1.2;
const B = 0.75;
const K = 10;
const SCORER = "fts5-unicode61-one-column-bm25-active-k1=1.2-b=.75";
const FORMAT = "cdg-active-rank-v1";

function sha256(buf) {
  return createHash("sha256").update(buf).digest("hex");
}

/** Unicode61 approximation: NFD, strip combining marks, lowercase, split non-alnum. */
function tokenize(text) {
  const stripped = text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  return stripped.split(/[^\p{L}\p{N}]+/u).filter((t) => t.length > 0);
}

/** FTS5 docsize blob: big-endian 7-bit varints, high bit set on all but the last. */
function docsizeTokens(blob) {
  const out = [];
  let value = 0;
  for (const byte of blob) {
    value = (value << 7) | (byte & 0x7f);
    if ((byte & 0x80) === 0) {
      out.push(value);
      value = 0;
    }
  }
  return out;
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

/** Python's float.hex(), needed because the documented receipt stores hex floats. */
function pyHex(value) {
  if (!Number.isFinite(value)) throw new Error("nonfinite score");
  if (value === 0) return Object.is(value, -0) ? "-0x0.0p+0" : "0x0.0p+0";
  const buf = new DataView(new ArrayBuffer(8));
  buf.setFloat64(0, value);
  const hi = buf.getUint32(0);
  const lo = buf.getUint32(4);
  const sign = hi >>> 31 ? "-" : "";
  let exponent = (hi >>> 20) & 0x7ff;
  let mantissa = (BigInt(hi & 0xfffff) << 32n) | BigInt(lo);
  let lead;
  if (exponent === 0) {
    lead = "0";
    exponent -= 1022;
  } else {
    lead = "1";
    exponent -= 1023;
  }
  let frac = mantissa.toString(16).padStart(13, "0").replace(/0+$/, "");
  if (frac === "") frac = "0";
  const e = exponent >= 0 ? "+" + exponent : String(exponent);
  return `${sign}0x${lead}.${frac}p${e}`;
}

/** Python json.dumps(sort_keys=True, separators=(",",":")) with ensure_ascii=True. */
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
        const hi = 0xd800 + (v >> 10);
        const lo = 0xdc00 + (v & 0x3ff);
        out += "\\u" + hi.toString(16).padStart(4, "0") + "\\u" + lo.toString(16).padStart(4, "0");
      } else out += "\\u" + cp.toString(16).padStart(4, "0");
    }
    return out + '"';
  }
  if (Array.isArray(value)) return "[" + value.map(pyJson).join(",") + "]";
  const keys = Object.keys(value).sort();
  return "{" + keys.map((k) => pyJson(k) + ":" + pyJson(value[k])).join(",") + "}";
}

function phraseTf(tokens, phraseTokens) {
  let count = 0;
  for (let i = 0; i + phraseTokens.length <= tokens.length; i++) {
    let ok = true;
    for (let j = 0; j < phraseTokens.length; j++) {
      if (tokens[i + j] !== phraseTokens[j]) {
        ok = false;
        break;
      }
    }
    if (ok) count++;
  }
  return count;
}

function main() {
  const [fixturePath, outPath] = process.argv.slice(2);
  const raw = readFileSync(fixturePath);
  const fixture = JSON.parse(raw.toString("utf8"));
  const fixtureSha = sha256(raw);

  const docs = new Map();
  for (const d of fixture.documents) {
    docs.set(d.path, d.revisions.map((r) => Buffer.from(r.bytes_b64, "base64")));
  }
  const db = new DatabaseSync(":memory:");
  db.exec(`CREATE TABLE revisions (g INTEGER PRIMARY KEY, path TEXT NOT NULL,
           ord INTEGER NOT NULL, body BLOB NOT NULL, sha256 TEXT NOT NULL);
           CREATE UNIQUE INDEX rev_path_ord ON revisions(path, ord);`);
  const insert = db.prepare("INSERT INTO revisions VALUES (?,?,?,?,?)");
  const byGeneration = new Map();
  fixture.ingestion.forEach((step, idx) => {
    const body = docs.get(step.path)[step.ord];
    const g = idx + 1;
    insert.run(g, step.path, step.ord, body, sha256(body));
    byGeneration.set(g, { path: step.path, ord: step.ord, body });
  });

  const receipts = [];
  const rejected = [];
  const snapshots = [];
  for (const cutoff of fixture.cutoffs) {
    const active = new Map();
    for (const [g, row] of byGeneration) {
      if (g > cutoff) continue;
      const cur = active.get(row.path);
      if (!cur || g > cur.g) active.set(row.path, { g, body: row.body });
    }
    db.exec("DROP TABLE IF EXISTS snap");
    db.exec(`CREATE VIRTUAL TABLE snap USING fts5(body, tokenize='unicode61')`);
    const put = db.prepare("INSERT INTO snap(rowid, body) VALUES (?,?)");
    for (const [path, row] of active) put.run(row.g, row.body.toString("utf8"));
    // lengths exactly as SQLite tokenised them
    const sizes = new Map();
    for (const r of db.prepare("SELECT id, sz FROM snap_docsize").all()) {
      sizes.set(r.id, docsizeTokens(r.sz)[0] ?? 0);
    }
    const tokens = new Map();
    for (const row of active.values()) {
      tokens.set(row.g, tokenize(row.body.toString("utf8")));
    }
    const n = active.size;
    let tokenTotal = 0;
    for (const dl of sizes.values()) tokenTotal += dl;
    // Independent prefix commitment: the published contract names the field but does
    // not pin its construction, so this is a separately defined chain that a reader
    // can recompute from the fields alone.
    const prefixInput = [...active.values()].sort((a, b) => a.g - b.g)
      .map((row) => [row.g, sizes.get(row.g) ?? 0]);
    const prefix = sha256(Buffer.from("REF-R240-prefix-v1\0" + pyJson(prefixInput), "utf8"));
    snapshots.push({ cutoff, active_documents: n, active_tokens: tokenTotal, prefix_sha256: prefix });

    for (const q of fixture.queries) {
      const phrases = q.phrases;
      const distinct = new Set(phrases).size === phrases.length;
      if (!distinct || !["AND", "OR"].includes(q.op) || phrases.length === 0) {
        rejected.push({ query: q, error: "unsupported query" });
        continue;
      }
      const tfPerPhrase = [];
      const df = [];
      for (const phrase of phrases) {
        const pt = tokenize(phrase);
        const tfs = new Map();
        let count = 0;
        for (const [g, toks] of tokens) {
          const tf = phraseTf(toks, pt);
          if (tf > 0) {
            tfs.set(g, tf);
            count++;
          }
        }
        tfPerPhrase.push(tfs);
        df.push(count);
      }
      let candidates;
      if (q.op === "AND") {
        candidates = new Set(tfPerPhrase[0].keys());
        for (const m of tfPerPhrase.slice(1)) {
          candidates = new Set([...candidates].filter((g) => m.has(g)));
        }
      } else {
        candidates = new Set();
        for (const m of tfPerPhrase) for (const g of m.keys()) candidates.add(g);
      }
      const avg = tokenTotal / n;
      const hits = [...candidates].map((g) => {
        let total = 0;
        phrases.forEach((_p, k) => {
          total += contribution(tfPerPhrase[k].get(g) ?? 0, sizes.get(g) ?? 0, avg, idf(n, df[k]));
        });
        return { g, score: -total };
      });
      hits.sort((a, b) => (a.score === b.score ? a.g - b.g : a.score - b.score));
      const rows = hits.slice(0, K).map((h) => ({
        g: h.g,
        article: byGeneration.get(h.g).path,
        ordinal: byGeneration.get(h.g).ord,
        source_sha256: sha256(byGeneration.get(h.g).body),
        score_hex: pyHex(h.score),
      }));
      const body = {
        format: FORMAT,
        scorer: SCORER,
        cutoff,
        phrases: [...phrases],
        op: q.op,
        k: K,
        prefix_sha256: prefix,
        active_documents: n,
        active_tokens: tokenTotal,
        phrase_df: df,
        hits: rows,
      };
      receipts.push({ query: q, cutoff, body, digest: sha256(Buffer.from(pyJson(body), "utf8")) });
    }
  }
  const sources = [...byGeneration].map(([g, row]) => ({
    g, path: row.path, ord: row.ord, sha256: sha256(row.body),
    bytes_b64: row.body.toString("base64"),
  }));
  db.close();
  const result = {
    role: "reference", runtime: `node ${process.versions.node}`,
    sqlite: process.versions.sqlite ?? "unknown", fixture_sha256: fixtureSha,
    snapshots, receipts, rejected, sources, correlation_id: `REF-${fixtureSha.slice(0, 12)}`,
  };
  writeFileSync(outPath, JSON.stringify(result, null, 2) + "\n");
  console.log(`REFERENCE receipts=${receipts.length} rejected=${rejected.length} sources=${sources.length}`);
}

main();
