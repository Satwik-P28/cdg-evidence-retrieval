#!/usr/bin/env python3
"""Audit documentation links and quoted numeric claims against committed artifacts.

Three independent checks, all driven by `research-governance/doc-claims.json`:

1. Links. Every relative link, image and reference definition in the link-scoped
   documents (README.md, docs/**) must resolve to a path that exists. Anchors are
   not resolved.

2. Numbers. Every measurement-shaped number in the audited documents must be
   either

     * bound by a claim: an exact quoted span, an exact printed token (sign,
       digits and unit), an exact occurrence count, recomputed from the
       committed artifact, report literal or ledger entry the claim names; or
     * covered by a contextual exception: an exact context string, in one named
       document, with an exact occurrence count, a declared kind
       (`not-a-measurement`, `withdrawn`, `unverified-measurement`) and a reason.

   An allowlisted token that appears anywhere outside its declared context still
   fails, so an exception cannot become a document-wide licence for a number.

3. Wording. Withdrawn claims (`19.4x`-style update speedups) must not reappear in
   any document the rule names, including README.md and the focus documents.

The document set is discovered from `documents.include`, not listed by hand, so a
new consolidation document is audited the moment it exists.

The exit status is 1 when any check fails. Nothing here edits documentation or
artifacts; it only reads them.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

MINUS = "\u2212"
SIGN = r"[+\u2212\-]?"
PLAIN = r"\d[\d,]*(?:\.\d+)?"
NUMBER = rf"{SIGN}{PLAIN}"
NUMBER_PLAIN = re.compile(r"\s*([+\u2212\-]?[0-9][0-9,]*(?:\.[0-9]+)?)")

# Units a technical document in this repository may quote. A number carrying one
# of these is a measurement and cannot go unaccounted. Sorted longest-first so
# `KB/s` is not read as `KB` and `KiB` is not read as `B`.
WORD_UNITS = [
    "KB/s", "MB/s", "GB/s", "queries/s", "tok/s",
    "KiB", "MiB", "GiB", "TiB",
    "KB", "MB", "GB", "TB", "kB",
    "µs", "us", "ns", "ms", "min", "hr", "sec", "bps", "pp", "%",
]
# `B`, `s`, `×` and `x` need their own boundaries: `B` must not be the tail of
# `MB`, and `s` must not be the start of `sec` or the end of `files`.
BOUNDARY_UNITS = ["B", "s"]
UNIT = (
    r"(?:(?:"
    + "|".join(re.escape(unit) for unit in sorted(WORD_UNITS, key=len, reverse=True))
    + r")(?![A-Za-z])"
    + r"|B(?![A-Za-z0-9])"
    + r"|s(?![A-Za-z0-9])"
    + r"|×"
    + r"|[xX](?![A-Za-z0-9]))"
)
TOKEN_RE = re.compile(rf"(?<![\w.])({NUMBER})([ \t\u00a0]?)({UNIT})?")

LINK_RE = re.compile(r"(?<!\!)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMAGE_RE = re.compile(r"!\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
REFDEF_RE = re.compile(r"^\s{0,3}\[(?P<id>[^\]]+)\]:\s*(?P<target>\S+)", re.MULTILINE)
FENCE_RE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
SCHEME_RE = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|#|//)")

RANGE_RE = re.compile(rf"(?<![\w.])({NUMBER})\s?[–—-]\s?({NUMBER})")
EXCEPTION_KINDS = ("not-a-measurement", "withdrawn", "unverified-measurement")
SOURCE_OPS = ("value", "difference", "ratio", "percent", "count", "factorial_interaction")

# Non-measurement number classes, so every numeric token is accounted for in the
# summary instead of silently disappearing from the scan.
EXCLUSION_PATTERNS = [
    ("date", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("version", re.compile(r"\bv?\d+\.\d+\.\d+\b")),
    ("clock-time", re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")),
    ("identifier", re.compile(r"(?:\bR#?|\b#|§|\bissue\s+|\bPR\s+|\bround\s+|\bPhase\s+)(\d[\d,]*)")),
    ("percentile", re.compile(r"\bp(\d{1,3})\b")),
]


# --------------------------------------------------------------------------
# findings
# --------------------------------------------------------------------------
@dataclass
class Finding:
    check: str  # "link" | "claim" | "number" | "registry" | "exception" | "forbidden"
    doc: str
    line: int
    message: str
    detail: str = ""

    def render(self) -> str:
        where = f"{self.doc}:{self.line}" if self.line else self.doc
        text = f"[{self.check}] {where}: {self.message}"
        if self.detail:
            text += f"\n         {self.detail}"
        return text


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    links_checked: int = 0
    documents: list[str] = field(default_factory=list)
    claims_checked: int = 0
    sources: dict[str, int] = field(default_factory=dict)
    measurements: int = 0
    measured_verified: int = 0
    measured_exception: dict[str, int] = field(default_factory=dict)
    measured_uncovered: int = 0
    non_measurement: dict[str, int] = field(default_factory=dict)
    exception_hits: dict[str, int] = field(default_factory=dict)
    exception_rules: dict[str, dict] = field(default_factory=dict)
    unused_exceptions: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings

    @property
    def non_measurement_total(self) -> int:
        return sum(self.non_measurement.values())


# --------------------------------------------------------------------------
# numeric helpers
# --------------------------------------------------------------------------
def to_decimal(text: str) -> Decimal:
    match = NUMBER_PLAIN.match(text)
    if not match:
        raise ValueError(f"not a printed number: {text!r}")
    return Decimal(match.group(1).replace(MINUS, "-").replace(",", ""))


def decimals_of(text: str) -> int:
    match = NUMBER_PLAIN.match(text)
    if not match:
        raise ValueError(f"not a printed number: {text!r}")
    cleaned = match.group(1).replace(MINUS, "-").replace(",", "")
    return len(cleaned.split(".", 1)[1]) if "." in cleaned else 0


def quantize(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def compare(printed: str, computed: Decimal, magnitude: bool = False) -> tuple[bool, str]:
    shown = to_decimal(printed)
    places = decimals_of(printed)
    if magnitude:
        shown, computed = abs(shown), abs(computed)
    left, right = quantize(shown, places), quantize(computed, places)
    return left == right, f"quoted {printed}, but the source gives {right}"


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def find_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists() or (candidate / "pyproject.toml").exists():
            return candidate
    return start


@dataclass
class Token:
    doc: str
    line: int
    start: int
    end: int
    raw: str
    number: str
    unit: str | None
    value: Decimal


def scan_tokens(rel: str, text: str) -> list[Token]:
    """Every numeric token outside fenced code, with its unit when it has one."""
    fences = [(m.start(), m.end()) for m in FENCE_RE.finditer(text)]
    tokens: list[Token] = []
    for match in TOKEN_RE.finditer(text):
        if any(start <= match.start() < end for start, end in fences):
            continue
        number = match.group(1)
        unit = match.group(3)
        tokens.append(Token(
            rel, line_of(text, match.start()), match.start(), match.end(),
            match.group(0).rstrip(), number, unit, to_decimal(number),
        ))
    return tokens


def exclusion_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for label, pattern in EXCLUSION_PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span()
            if match.groups():
                start, end = match.span(1)
            spans.append((start, end, label))
    for match in re.finditer(r"^[ \t]*(?:\d+\.|[-*])[ \t]", text, re.MULTILINE):
        spans.append((match.start(), match.end(), "list-marker"))
    for match in RANGE_RE.finditer(text):
        spans.append((match.start(2), match.end(2), "range"))
    return spans


def classify_non_measurement(text: str, start: int, spans: list[tuple[int, int, str]]) -> str:
    for span_start, span_end, label in spans:
        if span_start <= start < span_end:
            return label
    return "unitless"


# --------------------------------------------------------------------------
# links
# --------------------------------------------------------------------------
def doc_paths(root: Path, patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for pattern in patterns:
        matches = sorted(root.glob(pattern)) if any(ch in pattern for ch in "*?[") else [root / pattern]
        for path in matches:
            if path.is_file() and path not in found:
                found.append(path)
    return found


def check_links(root: Path, docs: list[Path]) -> tuple[list[Finding], int]:
    findings: list[Finding] = []
    checked = 0
    for doc in docs:
        rel = doc.relative_to(root).as_posix()
        text = doc.read_text(encoding="utf-8")
        for match in list(LINK_RE.finditer(text)) + list(IMAGE_RE.finditer(text)) + list(REFDEF_RE.finditer(text)):
            target = match.group("target").strip()
            if not target or SCHEME_RE.match(target):
                continue
            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if not path_part:
                continue
            checked += 1
            decoded = path_part.replace("%20", " ")
            resolved = (root / decoded.lstrip("/")) if path_part.startswith("/") else (doc.parent / decoded)
            if not resolved.exists():
                findings.append(Finding(
                    "link", rel, line_of(text, match.start()),
                    f"relative link target does not exist: {target}",
                ))
    return findings, checked


# --------------------------------------------------------------------------
# source resolution
# --------------------------------------------------------------------------
class SourceError(Exception):
    pass


def dig(data, path):
    node = data
    for key in path:
        if isinstance(key, int):
            node = node[key]
        else:
            if not isinstance(node, dict) or key not in node:
                raise SourceError(f"missing key {key!r} in path {path!r}")
            node = node[key]
    return node


def as_number(value, where: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise SourceError(f"{where} is not numeric: {value!r}")
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:  # pragma: no cover - defensive
        raise SourceError(f"{where} is not numeric: {value!r}") from exc


def _read(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        raise SourceError(f"source file missing: {rel}")
    return path.read_text(encoding="utf-8")


def _load_json(root: Path, cache: dict, aliases: dict, ref: str):
    file = aliases.get(ref, ref)
    if file not in cache:
        cache[file] = json.loads(_read(root, file))
    return cache[file]


def resolve(root: Path, spec: dict, cache: dict, artifacts: dict | None = None):
    """Return (value: Decimal, description: str, strength: str)."""
    kind = spec.get("kind")
    if kind == "json":
        aliases = artifacts or {}
        file = aliases.get(spec["file"], spec["file"])
        where = file
        if spec["expr"].get("op") == "value":
            where = f"{file}:{'.'.join(str(p) for p in spec['expr']['path'])}"
        return _eval_json(root, cache, aliases, spec["file"], spec["expr"]), where, "artifact"
    if kind == "literal":
        file = spec["file"]
        text = _read(root, file)
        section = spec.get("section")
        haystack, where = text, file
        if section:
            start = text.find(section)
            if start < 0:
                raise SourceError(f"section {section!r} not found in {file}")
            end = len(text)
            level = len(section) - len(section.lstrip("#")) if section.startswith("#") else 0
            if level:
                nxt = re.search(rf"^#{{1,{level}}} ", text[start + len(section):], re.MULTILINE)
                if nxt:
                    end = start + len(section) + nxt.start()
            haystack = text[start:end]
            where = f"{file} §{section.lstrip('# ')}"
        literal = spec["text"]
        if literal not in haystack:
            raise SourceError(f"literal {literal!r} not found in {where}")
        numbers = NUMBER_PLAIN.findall(literal)
        index = spec.get("occurrence", 1) - 1
        if not numbers or index >= len(numbers):
            raise SourceError(f"literal {literal!r} has no number at position {index + 1}")
        return to_decimal(numbers[index]), where, "literal"
    raise SourceError(f"unknown source kind {kind!r}")


def _eval_json(root: Path, cache: dict, aliases: dict, default_file: str, expr) -> Decimal:
    raw = _eval_json_raw(root, cache, aliases, default_file, expr)
    if isinstance(expr, dict) and "scale" in expr:
        raw = raw * Decimal(str(expr["scale"]))
    return raw


def _eval_json_raw(root: Path, cache: dict, aliases: dict, default_file: str, expr) -> Decimal:
    if isinstance(expr, list):
        return as_number(dig(_load_json(root, cache, aliases, default_file), expr), str(expr))
    file = expr.get("file", default_file)
    data = _load_json(root, cache, aliases, file)
    op = expr.get("op")
    if op == "value":
        return as_number(dig(data, expr["path"]), f"{file}:{expr['path']}")
    if op == "difference":
        return (_eval_json(root, cache, aliases, file, expr["to"])
                - _eval_json(root, cache, aliases, file, expr["from"]))
    if op == "ratio":
        return (_eval_json(root, cache, aliases, file, expr["to"])
                / _eval_json(root, cache, aliases, file, expr["from"]))
    if op == "percent":
        return (Decimal(100) * _eval_json(root, cache, aliases, file, expr["value"])
                / _eval_json(root, cache, aliases, file, expr["of"]))
    if op == "count":
        return Decimal(len(dig(data, expr["path"])))
    if op == "factorial_interaction":
        a, b, c, d = (_eval_json(root, cache, aliases, file, expr[k]) for k in "abcd")
        return (d - a) - ((c - a) + (b - a))
    raise SourceError(f"unknown op {op!r}")


def unit_of(text: str) -> str | None:
    """The unit attached to a printed value such as `−32.6984%` or `5,210,112 B`."""
    match = TOKEN_RE.fullmatch(text.strip())
    return match.group(3) if match else None


# --------------------------------------------------------------------------
# registry validation
# --------------------------------------------------------------------------
def validate_registry(root: Path, registry: dict, doc_files: dict[str, str]) -> list[Finding]:
    findings: list[Finding] = []
    path = registry.get("_path", "doc-claims.json")

    def bad(message: str, detail: str = "", doc: str | None = None, line: int = 0) -> None:
        findings.append(Finding("registry", doc or path, line, message, detail))

    if registry.get("version") != 2:
        bad(f"registry schema version must be 2, found {registry.get('version')!r}")
    for key in registry:
        if key not in {"version", "description", "documents", "link_docs", "artifacts",
                       "claims", "exceptions", "forbidden", "_path"}:
            bad(f"unknown registry key {key!r}")
    documents = registry.get("documents") or {}
    if not documents.get("include"):
        bad("documents.include is empty, so no document would be audited")
    if not doc_files:
        bad("documents.include matched no files")
    for pattern in documents.get("exclude", []):
        if not any(Path(name).match(pattern) for name in doc_files):
            bad(f"documents.exclude pattern {pattern!r} matches nothing, so it hides nothing and proves nothing")

    seen_ids: set[str] = set()
    for claim in registry.get("claims", []):
        cid = claim.get("id")
        if not cid:
            bad("claim without an id")
            continue
        if cid in seen_ids:
            bad(f"duplicate claim id {cid!r}")
        seen_ids.add(cid)
        for key in claim:
            if key not in {"id", "source", "sites", "magnitude", "note"}:
                bad(f"claim {cid!r}: unknown key {key!r}")
        source = claim.get("source") or {}
        kind = source.get("kind")
        if kind not in {"json", "literal"}:
            bad(f"claim {cid!r}: source kind must be 'json' or 'literal', found {kind!r}")
        elif kind == "json":
            if "file" not in source or "expr" not in source:
                bad(f"claim {cid!r}: json source needs 'file' and 'expr'")
            else:
                op = source["expr"].get("op") if isinstance(source["expr"], dict) else "path"
                if op not in SOURCE_OPS and op != "path":
                    bad(f"claim {cid!r}: unknown source op {op!r}")
        elif kind == "literal":
            for key in ("file", "text"):
                if key not in source:
                    bad(f"claim {cid!r}: literal source needs {key!r}")
            if "file" in source and not (root / source["file"]).is_file():
                bad(f"claim {cid!r}: literal source file missing: {source['file']}")
        sites = claim.get("sites") or []
        if not sites:
            bad(f"claim {cid!r} declares no sites")
        for site in sites:
            _validate_site(cid, site, doc_files, bad)

    exception_ids: set[str] = set()
    for rule in registry.get("exceptions", []):
        rid = rule.get("id")
        if not rid:
            bad("exception without an id")
            continue
        if rid in exception_ids:
            bad(f"duplicate exception id {rid!r}")
        exception_ids.add(rid)
        for key in rule:
            if key not in {"id", "kind", "doc", "context", "tokens", "count", "reason"}:
                bad(f"exception {rid!r}: unknown key {key!r}")
        if rule.get("kind") not in EXCEPTION_KINDS:
            bad(f"exception {rid!r}: kind must be one of {EXCEPTION_KINDS}, found {rule.get('kind')!r}")
        if not rule.get("reason"):
            bad(f"exception {rid!r}: needs a reason")
        doc = rule.get("doc")
        if doc not in doc_files:
            bad(f"exception {rid!r}: doc {doc!r} is not an audited document")
            continue
        context = rule.get("context") or ""
        if not context:
            bad(f"exception {rid!r}: needs a context string; document-wide allowlists are not accepted")
            continue
        if context not in doc_files[doc]:
            bad(f"exception {rid!r}: context no longer appears in {doc}", f"context: {context!r}")
        if not isinstance(rule.get("count"), int) or rule.get("count", 0) < 1:
            bad(f"exception {rid!r}: needs an integer count of at least 1")
        tokens = rule.get("tokens") or []
        if not tokens:
            bad(f"exception {rid!r}: needs the exact token(s) it covers")
        for token in tokens:
            parsed = TOKEN_RE.fullmatch(token)
            if not parsed or not parsed.group(3):
                bad(f"exception {rid!r}: {token!r} is not a measurement token")
            elif token not in context:
                bad(f"exception {rid!r}: token {token!r} does not appear in its context")

    for rule in registry.get("forbidden", []):
        if not rule.get("id"):
            bad("forbidden rule without an id")
        if not rule.get("docs"):
            bad(f"forbidden rule {rule.get('id')!r} names no documents")
        for pattern in rule.get("docs", []):
            if not doc_paths(root, [pattern]):
                bad(f"forbidden rule {rule.get('id')!r}: pattern {pattern!r} matches no document")
        try:
            re.compile(rule.get("regex", ""))
        except re.error as exc:
            bad(f"forbidden rule {rule.get('id')!r}: invalid regex ({exc})")
        if not rule.get("reason"):
            bad(f"forbidden rule {rule.get('id')!r}: needs a reason")
    return findings


def _validate_site(cid: str, site: dict, doc_files: dict[str, str], bad) -> None:
    for key in site:
        if key not in {"doc", "quote", "token", "value", "count", "magnitude"}:
            bad(f"claim {cid!r}: unknown site key {key!r}")
    doc = site.get("doc")
    if doc not in doc_files:
        bad(f"claim {cid!r}: points at {doc!r}, which is not an audited document")
        return
    quote = site.get("quote") or ""
    if not quote:
        bad(f"claim {cid!r}: site needs a quote")
        return
    count = site.get("count")
    if not isinstance(count, int) or count < 1:
        bad(f"claim {cid!r}: site needs an integer count of at least 1 (found {count!r})")
    text = doc_files[doc]
    occurrences = text.count(quote)
    if isinstance(count, int) and occurrences != count:
        found = text.find(quote)
        line = line_of(text, found) if found >= 0 else _locate(text, quote)
        detail = f"quote: {quote!r}"
        if found < 0:
            detail += "\n         " + _context(text, quote)
        bad(f"claim {cid!r}: quote occurs {occurrences} time(s) in {doc}, registry declares {count}",
            detail, doc=doc, line=line)
    token = site.get("token")
    if not token:
        bad(f"claim {cid!r}: site needs the exact printed token it asserts")
        return
    parsed = TOKEN_RE.fullmatch(token)
    if not parsed:
        bad(f"claim {cid!r}: {token!r} is not a printed token (sign and digits are required)")
        return
    if token not in quote:
        bad(f"claim {cid!r}: token {token!r} does not appear in its quote")
    else:
        text = doc_files[doc]
        start = text.find(quote)
        before = text[max(0, start - 1):start]
        if before and before in "+\u2212-":
            bad(f"claim {cid!r}: quote begins at a sign, so the sign of {token!r} is unverified",
                "extend the quote to include the sign")
        tail = text[start + len(quote):]
        if re.match(r"[ \t]?(?:" + UNIT + ")", tail):
            bad(f"claim {cid!r}: quote stops before a unit, so the unit of {token!r} is unverified",
                f"next characters: {tail[:12]!r}")
    value = site.get("value")
    if value is None:
        bad(f"claim {cid!r}: site needs a value")
        return
    try:
        same_number = to_decimal(value) == to_decimal(token)
    except ValueError:
        bad(f"claim {cid!r}: value {value!r} is not a printed number")
        return
    if not same_number:
        bad(f"claim {cid!r}: value {value!r} does not equal the declared token {token!r}")
    declared_unit = unit_of(value)
    if declared_unit is not None and parsed.group(3) is not None and declared_unit != parsed.group(3):
        bad(f"claim {cid!r}: value unit {declared_unit!r} contradicts token unit {parsed.group(3)!r}")
    if declared_unit is not None and parsed.group(3) is None:
        # `0.16–1.29%` is a range whose unit is printed once, on the last number.
        carried = re.search(re.escape(token) + r"\s?[–—-]\s?" + NUMBER + r"\s?" + re.escape(declared_unit), quote)
        if not carried:
            bad(f"claim {cid!r}: value unit {declared_unit!r} is not carried by the token "
                f"{token!r} or an adjacent range")


# --------------------------------------------------------------------------
# claim and exception checking
# --------------------------------------------------------------------------
def check_claims(root: Path, registry: dict, doc_files: dict[str, str]) -> Report:
    report = Report(documents=sorted(doc_files))
    findings: list[Finding] = []
    cache: dict = {}
    coverage: dict[str, list[tuple[int, int, str]]] = {name: [] for name in doc_files}
    exceptions = registry.get("exceptions", [])
    exempt_spans: dict[str, list[tuple[int, int]]] = {name: [] for name in doc_files}
    exempt_raw: dict[str, set[str]] = {name: set() for name in doc_files}
    exception_applied: dict[str, int] = {rule.get("id", "?"): 0 for rule in exceptions}

    for claim in registry.get("claims", []):
        cid = claim.get("id", "?")
        for site in claim.get("sites", []):
            findings.extend(_check_site(root, cache, registry, claim, cid, site, doc_files, coverage, report))

    # contextual exceptions
    for rule in exceptions:
        rid = rule.get("id", "?")
        doc = rule.get("doc", "")
        text = doc_files.get(doc)
        if text is None:
            continue
        context = rule.get("context", "")
        tokens = rule.get("tokens", [])
        positions = _all_positions(text, context) if context else []
        declared = rule.get("count")
        if isinstance(declared, int) and len(positions) != declared:
            findings.append(Finding(
                "exception", doc, line_of(text, positions[0]) if positions else 0,
                f"exception {rid!r}: context occurs {len(positions)} time(s), registry declares {declared}",
                f"context: {context!r}",
            ))
        for pos in positions:
            span = text[pos:pos + len(context)]
            for match in TOKEN_RE.finditer(span):
                raw = match.group(0).rstrip()
                if raw in tokens:
                    exempt_spans[doc].append((pos + match.start(), pos + match.end()))
                    exempt_raw[doc].add(raw)
                    exception_applied[rid] = exception_applied.get(rid, 0) + 1
        for token in tokens:
            inside = any(text.find(token, s, e) >= 0 for s, e in exempt_spans[doc]) if token else False
            if not inside:
                findings.append(Finding(
                    "exception", doc, 0,
                    f"exception {rid!r}: declared token {token!r} no longer occurs inside its context",
                ))

    # completeness: every measurement token must be covered exactly once
    for name, text in doc_files.items():
        spans = exclusion_spans(text)
        quoted_spans = coverage[name]
        for token in scan_tokens(name, text):
            if token.unit is None:
                label = classify_non_measurement(text, token.start, spans)
                inside_quote = any(s <= token.start and token.end <= e for s, e, _ in quoted_spans)
                key = "unitless-in-quotation" if inside_quote and label == "unitless" else label
                report.non_measurement[key] = report.non_measurement.get(key, 0) + 1
                continue
            report.measurements += 1
            covered = any(s <= token.start and token.end <= e and raw == token.raw
                          for s, e, raw in quoted_spans)
            if covered:
                report.measured_verified += 1
                continue
            exempt = any(s <= token.start and token.end <= e for s, e in exempt_spans[name])
            if exempt:
                kind = next((r.get("kind") for r in exceptions
                             if r.get("doc") == name and token.raw in r.get("tokens", [])), "?")
                report.measured_exception[kind] = report.measured_exception.get(kind, 0) + 1
                continue
            report.measured_uncovered += 1
            escaped = _escaped_exception(token, name, exceptions, text, exempt_spans[name])
            findings.append(Finding(
                "number", name, token.line,
                f"measurement {token.raw!r} is not traceable",
                escaped or ("no claim covers it and no contextual exception declares it; bind it to an "
                            "artifact or add an exception with a reason"),
            ))

    # allowlisted tokens must not appear outside their declared context
    for rule in exceptions:
        rid, doc = rule.get("id", "?"), rule.get("doc", "")
        text = doc_files.get(doc)
        if text is None:
            continue
        for token in rule.get("tokens", []):
            for start in _all_positions(text, token):
                if any(s <= start and start + len(token) <= e for s, e in exempt_spans[doc]):
                    continue
                findings.append(Finding(
                    "exception", doc, line_of(text, start),
                    f"exception {rid!r}: token {token!r} appears outside its declared context",
                    f"context: {rule.get('context')!r}",
                ))
        if exception_applied.get(rid, 0) == 0 and text is not None:
            report.unused_exceptions.append(f"{rid} ({rule.get('context')!r})")

    report.exception_hits = {k: v for k, v in exception_applied.items() if v}
    report.exception_rules = {rule.get("id", "?"): rule for rule in exceptions}
    _check_forbidden(root, registry, doc_files, findings)
    report.findings = findings
    return report


def _check_site(root, cache, registry, claim, cid, site, doc_files, coverage, report) -> list[Finding]:
    findings: list[Finding] = []
    doc = site.get("doc", "")
    text = doc_files.get(doc)
    if text is None:
        return findings
    quote = site.get("quote", "")
    token = site.get("token", "")
    asserted = site.get("value", "")
    count = site.get("count", 1)
    source_kind = (claim.get("source") or {}).get("kind")
    if source_kind not in {"json", "literal"}:
        return findings  # validate_registry already reports the malformed source
    positions = _all_positions(text, quote)
    if not positions:
        return findings  # validate_registry already reports the missing quote
    if len(positions) != count:
        count = min(count, len(positions)) if isinstance(count, int) else 0
    for pos in positions[:count]:
        span = text[pos:pos + len(quote)]
        hits = [m for m in TOKEN_RE.finditer(span) if m.group(0).rstrip() == token]
        line = line_of(text, pos)
        if not hits:
            findings.append(Finding(
                "registry", doc, line,
                f"claim {cid!r}: quote no longer contains the declared token {token!r}",
                f"quote: {quote!r}",
            ))
            continue
        for match in hits:
            coverage[doc].append((pos + match.start(), pos + match.end(), token))
        magnitude = site.get("magnitude", claim.get("magnitude", False))
        report.claims_checked += 1
        try:
            computed, where, strength = resolve(root, claim["source"], cache, registry.get("artifacts"))
        except SourceError as exc:
            findings.append(Finding("claim", doc, line, f"claim {cid!r}: source could not be read", str(exc)))
            continue
        except (KeyError, TypeError) as exc:
            findings.append(Finding("claim", doc, line, f"claim {cid!r}: malformed source", str(exc)))
            continue
        report.sources[strength] = report.sources.get(strength, 0) + 1
        ok, detail = compare(asserted, computed, magnitude)
        if not ok:
            findings.append(Finding("claim", doc, line, f"claim {cid!r}: {detail}", f"source: {where}"))
    return findings


def _escaped_exception(token: Token, doc: str, exceptions: list[dict], text: str, spans) -> str:
    """Explain a failure that looks like it escaped a contextual exception."""
    for rule in exceptions:
        if rule.get("doc") != doc:
            continue
        for declared in rule.get("tokens", []):
            if declared == token.raw:
                return (f"token is declared by exception {rule.get('id')!r}, but this occurrence is "
                        f"outside its context {rule.get('context')!r}")
    return ""


def _check_forbidden(root: Path, registry: dict, doc_files: dict[str, str], findings: list[Finding]) -> None:
    extra = doc_paths(root, registry.get("link_docs", []))
    extra_text = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in extra}
    pool = dict(doc_files)
    for name, text in extra_text.items():
        pool.setdefault(name, text)
    for rule in registry.get("forbidden", []):
        targets = []
        for pattern in rule.get("docs", []):
            for name in pool:
                if name == pattern or Path(name).match(pattern):
                    targets.append(name)
        if not targets:
            findings.append(Finding(
                "forbidden", registry.get("_path", "doc-claims.json"), 0,
                f"forbidden rule {rule.get('id')!r} names {rule.get('docs')!r}, matching no audited document",
            ))
            continue
        pattern = re.compile(rule.get("regex", ""))
        for name in sorted(set(targets)):
            text = pool[name]
            for match in pattern.finditer(text):
                findings.append(Finding(
                    "forbidden", name, line_of(text, match.start()),
                    f"withdrawn or disallowed wording reappeared: {match.group(0)!r}",
                    rule.get("reason", ""),
                ))


def _all_positions(text: str, needle: str) -> list[int]:
    if not needle:
        return []
    positions, start = [], text.find(needle)
    while start >= 0:
        positions.append(start)
        start = text.find(needle, start + 1)
    return positions


def _context(text: str, quote: str) -> str:
    """What the document says where the quote used to be."""
    line = _locate(text, quote)
    if not line:
        return "the registry is stale, or the document wording changed beyond recognition"
    actual = text.splitlines()[line - 1].strip()
    if len(actual) > 160:
        actual = actual[:157] + "..."
    return f"the registry is stale or the wording changed; line {line} now reads: {actual!r}"


def _locate(text: str, quote: str) -> int:
    """Best-effort line for a quote that no longer exists, for the failure message."""
    parts = [p for p in NUMBER_PLAIN.split(quote)
             if p and p.strip() and not NUMBER_PLAIN.fullmatch(p)]
    if parts:
        pattern = r"[^\n]{0,24}".join(re.escape(p) for p in parts)
        found = re.search(pattern, text)
        if found:
            return line_of(text, found.start())
    for size in range(min(len(quote), 60), 11, -3):
        probe = quote[:size].strip()
        if len(probe) < 8:
            break
        found = text.find(probe)
        if found >= 0:
            return line_of(text, found)
    return 0


# --------------------------------------------------------------------------
# entry points
# --------------------------------------------------------------------------
def document_texts(root: Path, registry: dict) -> dict[str, str]:
    config = registry.get("documents") or {}
    excluded = config.get("exclude", [])
    texts: dict[str, str] = {}
    for path in doc_paths(root, config.get("include", [])):
        rel = path.relative_to(root).as_posix()
        if any(Path(rel).match(pattern) for pattern in excluded):
            continue
        texts[rel] = path.read_text(encoding="utf-8")
    return texts


def audit(root: Path, registry_path: Path, links: bool = True, claims: bool = True) -> Report:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry["_path"] = (registry_path.relative_to(root).as_posix()
                         if registry_path.is_relative_to(root) else str(registry_path))
    report = Report()
    if links:
        link_findings, checked = check_links(root, doc_paths(root, registry.get("link_docs", [])))
        report.findings.extend(link_findings)
        report.links_checked = checked
    if claims:
        doc_files = document_texts(root, registry)
        validation = validate_registry(root, registry, doc_files)
        claim_report = check_claims(root, registry, doc_files)
        report.findings.extend(validation)
        report.findings.extend(claim_report.findings)
        for attribute in ("documents", "claims_checked", "sources", "measurements",
                          "measured_verified", "measured_exception", "measured_uncovered",
                          "non_measurement", "exception_hits", "exception_rules",
                          "unused_exceptions"):
            setattr(report, attribute, getattr(claim_report, attribute))
    return report


def render(report: Report) -> str:
    lines: list[str] = []
    for finding in report.findings:
        lines.append(finding.render())
    if lines:
        lines.append("")
    lines.append(f"links checked: {report.links_checked}")
    lines.append(f"documents audited: {len(report.documents)} (discovered, not hand-listed)")
    lines.append(f"quoted claims checked: {report.claims_checked}")
    if report.sources:
        detail = ", ".join(f"{k} {v}" for k, v in sorted(report.sources.items()))
        lines.append(f"claim sources: {detail}")
    lines.append(f"measurement tokens: {report.measurements}")
    lines.append(f"  verified by a claim: {report.measured_verified}")
    exceptions = ", ".join(f"{k} {v}" for k, v in sorted(report.measured_exception.items())) or "none"
    lines.append(f"  covered by a contextual exception: {exceptions}")
    lines.append(f"  uncovered: {report.measured_uncovered}")
    lines.append(f"non-measurement tokens: {report.non_measurement_total}")
    for key, value in sorted(report.non_measurement.items()):
        lines.append(f"  {key}: {value}")
    if report.exception_hits:
        lines.append("contextual exceptions applied:")
        for rid, count in sorted(report.exception_hits.items()):
            rule = report.exception_rules.get(rid, {})
            lines.append(f"  {count}x {rid} [{rule.get('kind', '?')}] {rule.get('doc', '')} "
                         f"context {rule.get('context', '')!r}")
    unverified = [rid for rid, rule in report.exception_rules.items()
                  if rule.get("kind") == "unverified-measurement"]
    if unverified:
        lines.append("UNVERIFIED (declared measurements with no committed source; recorded for follow-up):")
        for rid in unverified:
            rule = report.exception_rules[rid]
            lines.append(f"  {rid}: {rule.get('context')!r} — {rule.get('reason')}")
    if report.unused_exceptions:
        lines.append("WARNING unused exceptions (their context no longer occurs; remove or rebind):")
        for key in report.unused_exceptions:
            lines.append(f"  {key}")
    lines.append("RESULT: pass" if report.ok else f"RESULT: fail ({len(report.findings)} finding(s))")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=None, help="repository root (default: auto-detect)")
    parser.add_argument("--registry", default="research-governance/doc-claims.json")
    parser.add_argument("--links-only", action="store_true")
    parser.add_argument("--claims-only", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else find_root(Path(__file__).resolve().parent)
    registry = Path(args.registry)
    if not registry.is_absolute():
        registry = root / registry
    report = audit(root, registry, links=not args.claims_only, claims=not args.links_only)
    print(render(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
