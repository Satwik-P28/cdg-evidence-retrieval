#!/usr/bin/env node
/**
 * R287: locate the four negative controls that Node 22.23.5 accepts and Node
 * 24.22.1 rejects.
 *
 * The R242 reference mutates byte 4 (XOR 0x01) of the first frame of each of
 * 100 histories and counts the mutation as detected when the decoder path
 * raises, changes the length, or changes the source digest. This probe replays
 * that single control per history and records, for each one, the raw frame
 * bytes that differ, the decoder outcome, and the decoded digests, so the
 * divergence between runtimes can be classified rather than hypothesised.
 *
 * Usage: node runtime_probe.mjs <fixture.json> <production.json> <out.json>
 */
import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { zstdDecompressSync } from "node:zlib";

const sha256 = (b) => createHash("sha256").update(b).digest("hex");

const [, , histPath, prodPath, outPath] = process.argv;
const prod = JSON.parse(readFileSync(prodPath, "utf8"));
const decoded = new Map();
const controls = [];

for (const h of prod.histories) {
  const frames = h.frames ?? [];
  if (frames.length === 0) continue;
  // full independent decode of the history so dictionaries are available
  for (const f of frames) {
    const frame = Buffer.from(f.frame_b64, "base64");
    try {
      const raw = f.depth === 0
        ? zstdDecompressSync(frame)
        : zstdDecompressSync(frame, { dictionary: decoded.get(f.parent_g) });
      if (raw.length === f.n && sha256(raw) === f.source_sha256) decoded.set(f.g, raw);
    } catch {
      /* the positive control is R242's job; here we only need dictionaries */
    }
  }
  const f = frames[0];
  const frame = Buffer.from(f.frame_b64, "base64");
  const pos = Math.min(4, frame.length - 1);
  const corrupted = Buffer.from(frame);
  corrupted[pos] ^= 0x01;
  const rec = {
    history: h.id,
    g: f.g,
    depth: f.depth,
    frame_len: frame.length,
    pos,
    byte_before: frame[pos],
    byte_after: corrupted[pos],
    frame_sha256: sha256(frame),
    corrupted_sha256: sha256(corrupted),
    n: f.n,
    source_sha256: f.source_sha256,
  };
  try {
    const raw = f.depth === 0
      ? zstdDecompressSync(corrupted)
      : zstdDecompressSync(corrupted, { dictionary: decoded.get(f.parent_g) });
    rec.outcome = "DECODED";
    rec.length_ok = raw.length === f.n;
    rec.digest_ok = sha256(raw) === f.source_sha256;
    rec.raw_len = raw.length;
    rec.raw_sha256 = sha256(raw);
    rec.detected = !(rec.length_ok && rec.digest_ok);
  } catch (err) {
    rec.outcome = "THREW";
    rec.error_name = err?.name ?? null;
    rec.error_code = err?.code ?? null;
    rec.error_message = String(err?.message ?? err).slice(0, 200);
    rec.detected = true;
  }
  controls.push(rec);
}

const result = {
  round: 287,
  role: "runtime_probe",
  node: process.version,
  versions: {
    node: process.version,
    v8: process.versions.v8,
    zstd: process.versions.zstd ?? null,
    zlib: process.versions.zlib ?? null,
  },
  production_fixture_sha256: prod.fixture_sha256 ?? null,
  controls: controls.length,
  detected: controls.filter((c) => c.detected).length,
  undetected: controls.filter((c) => !c.detected).map((c) => c.history),
  rows: controls,
};
writeFileSync(outPath, JSON.stringify(result, null, 2) + "\n");
console.log(JSON.stringify({
  node: process.version,
  zstd: process.versions.zstd ?? null,
  controls: result.controls,
  detected: result.detected,
  undetected: result.undetected,
}));
