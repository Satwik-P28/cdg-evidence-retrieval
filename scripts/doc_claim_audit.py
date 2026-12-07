#!/usr/bin/env python3
"""Audit documentation links and quoted numeric claims against committed artifacts.

Two independent checks, both driven by `research-governance/doc-claims.json`:

1. Links. Every relative link, image and reference definition in the audited
   documents must resolve to a path that exists in the repository. Anchors are
   not resolved (see --anchors).

2. Numbers. Every quoted numeric claim is bound to a committed artifact, a
   committed report literal, or a ledger entry, and the printed value is
   recomputed from that source. A measurement-shaped number that is neither
   registered nor explicitly allowlisted is a failure, so a new unverified
   figure cannot appear silently. Allowlisted numbers (dates, versions, file
   counts, thresholds) carry a reason and are reported at the end, never hidden.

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
NUMBER = r"(?:−|-)?\d[\d,]*(?:\.\d+)?"
UNIT = r"(?:%|\bB\b|µs|\bms\b|\bpp\b|×)"
TOKEN_RE = re.compile(rf"(?<![\w.])({NUMBER})(\s*)({UNIT})?")
LINK_RE = re.compile(r"(?<!\!)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMAGE_RE = re.compile(r"!\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
REFDEF_RE = re.compile(r"^\s{0,3}\[(?P<id>[^\]]+)\]:\s*(?P<target>\S+)", re.MULTILINE)
FENCE_RE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
SCHEME_RE = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|#|//)")


# --------------------------------------------------------------------------
# findings
# --------------------------------------------------------------------------
@dataclass
class Finding:
    check: str  # "link" | "claim" | "number" | "registry" | "forbidden"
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
    claims_checked: int = 0
    sources: dict[str, int] = field(default_factory=dict)
    allowlist_hits: dict[str, int] = field(default_factory=dict)
    unverified_hits: dict[str, int] = field(default_factory=dict)
    unused_allowlist: list[str] = field(default_factory=list)
    numbers_seen: int = 0

    @property
    def ok(self) -> bool:
        return not self.findings

    def allowlist_groups(self):
        return (sorted(self.allowlist_hits.items()), sorted(self.unverified_hits.items()))


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
PLAIN_NUMBER = re.compile(r"\s*([−-]?[0-9][0-9,]*(?:\.[0-9]+)?)")


def to_decimal(text: str) -> Decimal:
    match = PLAIN_NUMBER.match(text)
    if not match:
        raise ValueError(f"not a printed number: {text!r}")
    return Decimal(match.group(1).replace(MINUS, "-").replace(",", ""))


def decimals_of(text: str) -> int:
    match = PLAIN_NUMBER.match(text)
    if not match:
        raise ValueError(f"not a printed number: {text!r}")
    cleaned = match.group(1).replace(MINUS, "-").replace(",", "")
    return len(cleaned.split(".", 1)[1]) if "." in cleaned else 0


def quantize(value: Decimal, decimals: int) -> Decimal:
    exp = Decimal(1).scaleb(-decimals)
    return value.quantize(exp, rounding=ROUND_HALF_UP)


def compare(printed: str, computed: Decimal, magnitude: bool = False,
            decimals: int | None = None) -> tuple[bool, str]:
    """Compare a printed figure to a computed one at the printed precision."""
    shown = to_decimal(printed)
    places = decimals_of(printed) if decimals is None else decimals
    if magnitude:
        shown = abs(shown)
        computed = abs(computed)
    left = quantize(shown, places)
    right = quantize(computed, places)
    return left == right, f"quoted {printed}, but the source gives {right}"


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def find_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists() or (candidate / "pyproject.toml").exists():
            return candidate
    return start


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
# numeric tokens
# --------------------------------------------------------------------------
@dataclass
class Token:
    doc: str
    line: int
    start: int
    end: int
    text: str
    raw: str
    unit: str | None
    value: Decimal


def scan_numbers(rel: str, text: str) -> list[Token]:
    tokenless = list(FENCE_RE.finditer(text))
    tokens: list[Token] = []
    for match in TOKEN_RE.finditer(text):
        if any(f.start() <= match.start() < f.end() for f in tokenless):
            continue
        number, _, unit = match.group(1), match.group(2), match.group(3)
        tokens.append(Token(rel, line_of(text, match.start()), match.start(),
                            match.end(), number, match.group(0), unit, to_decimal(number)))
    return tokens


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
        haystack = text
        where = file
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


NUMBER_PLAIN = re.compile(NUMBER)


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


def _eval_json(root: Path, cache: dict, aliases: dict, default_file: str, expr) -> Decimal:
    raw = _eval_json_raw(root, cache, aliases, default_file, expr)
    if isinstance(expr, dict) and "scale" in expr:
        raw = raw * Decimal(str(expr["scale"]))
    return raw


def _eval_json_raw(root: Path, cache: dict, aliases: dict, default_file: str, expr) -> Decimal:
    """A path list reads a number; a dict carries its own op and optional file."""
    if isinstance(expr, list):
        return as_number(dig(_load_json(root, cache, aliases, default_file), expr), str(expr))
    file = expr.get("file", default_file)
    data = _load_json(root, cache, aliases, file)
    op = expr["op"]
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


# --------------------------------------------------------------------------
# claims
# --------------------------------------------------------------------------
def check_claims(root: Path, registry: dict, docs: list[Path]) -> tuple[list[Finding], Report]:
    report = Report()
    findings: list[Finding] = []
    doc_text = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") for p in docs}
    cache: dict = {}
    covered: dict[str, list[tuple[int, int, str]]] = {name: [] for name in doc_text}

    for claim in registry.get("claims", []):
        cid = claim["id"]
        if not claim.get("sites"):
            findings.append(Finding("registry", registry["_path"], 0, f"claim {cid!r} declares no sites"))
            continue
        for site in claim["sites"]:
            doc = site["doc"]
            if doc not in doc_text:
                findings.append(Finding("registry", doc, 0,
                                        f"claim {cid!r} points at {doc}, which is not an audited document"))
                continue
            text = doc_text[doc]
            quote = site["quote"]
            asserted = site["value"]
            occurrences = site.get("occurrences", 1)
            positions = []
            start = text.find(quote)
            while start >= 0:
                positions.append(start)
                start = text.find(quote, start + 1)
            if len(positions) < occurrences:
                where = line_of(text, positions[0]) if positions else _locate(text, quote)
                findings.append(Finding(
                    "registry", doc, where,
                    f"claim {cid!r}: expected {occurrences} occurrence(s) of {quote!r}, found {len(positions)}",
                    _context(text, quote),
                ))
                if not positions:
                    continue
            magnitude = site.get("magnitude", claim.get("magnitude", False))
            for pos in positions[:occurrences]:
                span_start, span_end = pos, pos + len(quote)
                line = line_of(text, span_start)
                if not _span_asserts(quote, asserted, magnitude):
                    findings.append(Finding(
                        "registry", doc, line,
                        f"claim {cid!r}: quoted span {quote!r} does not contain the asserted value {asserted}",
                    ))
                    continue
                covered[doc].append((span_start, span_end, asserted))
                report.claims_checked += 1
                try:
                    computed, where, strength = resolve(root, claim["source"], cache, registry.get("artifacts"))
                except SourceError as exc:
                    findings.append(Finding("claim", doc, line,
                                            f"claim {cid!r}: source could not be read",
                                            str(exc)))
                    continue
                report.sources[strength] = report.sources.get(strength, 0) + 1
                ok, detail = compare(asserted, computed, magnitude)
                if not ok:
                    findings.append(Finding(
                        "claim", doc, line,
                        f"claim {cid!r}: {detail}",
                        f"source: {where}",
                    ))

    # completeness: every measurement-shaped token must be covered or allowlisted
    allowlist = registry.get("allowlist", [])
    used: set[int] = set()
    forbidden = registry.get("forbidden", [])
    for name, text in doc_text.items():
        tokens = scan_numbers(name, text)
        report.numbers_seen += len(tokens)
        for token in tokens:
            if not token.unit:
                continue
            if any(s <= token.start and token.end <= e and
                   _same(asserted, token.value) for s, e, asserted in covered[name]):
                continue
            rule_hit = None
            for index, rule in enumerate(allowlist):
                if not any(name == d or Path(name).match(d) for d in rule["docs"]):
                    continue
                if not re.fullmatch(rule["value_regex"], token.text):
                    continue
                if "unit" in rule and rule["unit"] != token.unit:
                    continue
                rule_hit = (index, rule)
                break
            if rule_hit:
                index, rule = rule_hit
                used.add(index)
                key = f"{rule['value_regex']} ({rule['reason']})"
                bucket = report.allowlist_hits if rule.get("verified", True) else report.unverified_hits
                bucket[key] = bucket.get(key, 0) + 1
                continue
            findings.append(Finding(
                "number", name, token.line,
                f"quoted {token.raw} is not traceable",
                "no registry claim covers it and no allowlist rule matches; "
                "bind it to an artifact or add an allowlist reason",
            ))
        for rule in forbidden:
            if not any(name == d or Path(name).match(d) for d in rule["docs"]):
                continue
            for match in re.finditer(rule["regex"], text):
                findings.append(Finding(
                    "forbidden", name, line_of(text, match.start()),
                    f"withdrawn or disallowed wording reappeared: {match.group(0)!r}",
                    rule["reason"],
                ))
    report.unused_allowlist = [
        f"{rule['value_regex']} ({rule['reason']})"
        for index, rule in enumerate(allowlist)
        if index not in used
    ]
    return findings, report


def _locate(text: str, quote: str) -> int:
    """Best-effort line for a quote that no longer exists, for the failure message.

    The usual drift is a changed digit, so the search treats number runs as
    wildcards and requires the surrounding wording to still be there.
    """
    parts = [p for p in NUMBER_PLAIN.split(quote) if p and p.strip()]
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


def _context(text: str, quote: str) -> str:
    """Show what the document says where the quote used to be."""
    line = _locate(text, quote)
    if not line:
        return "the registry is stale, or the document wording changed beyond recognition"
    actual = text.splitlines()[line - 1].strip()
    if len(actual) > 160:
        actual = actual[:157] + "..."
    return f"the registry is stale or the wording changed; line {line} now reads: {actual!r}"


def _same(asserted: str, value: Decimal) -> bool:
    ok, _ = compare(asserted, value)
    return ok


def _span_asserts(quote: str, asserted: str, magnitude: bool) -> bool:
    target = abs(to_decimal(asserted)) if magnitude else to_decimal(asserted)
    for match in TOKEN_RE.finditer(quote):
        candidate = to_decimal(match.group(1))
        if magnitude:
            candidate = abs(candidate)
        if quantize(candidate, decimals_of(asserted)) == quantize(target, decimals_of(asserted)):
            return True
    return False


# --------------------------------------------------------------------------
# entry points
# --------------------------------------------------------------------------
def audit(root: Path, registry_path: Path, links: bool = True, claims: bool = True) -> Report:
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry["_path"] = registry_path.relative_to(root).as_posix() if registry_path.is_relative_to(root) else str(registry_path)
    docs = doc_paths(root, registry["docs"])
    report = Report()
    if links:
        link_findings, checked = check_links(root, doc_paths(root, registry.get("link_docs", registry["docs"])))
        report.findings.extend(link_findings)
        report.links_checked = checked
    if claims:
        claim_findings, claim_report = check_claims(root, registry, docs)
        report.findings.extend(claim_findings)
        report.claims_checked = claim_report.claims_checked
        report.sources = claim_report.sources
        report.allowlist_hits = claim_report.allowlist_hits
        report.unverified_hits = claim_report.unverified_hits
        report.unused_allowlist = claim_report.unused_allowlist
        report.numbers_seen = claim_report.numbers_seen
    return report


def render(report: Report) -> str:
    lines: list[str] = []
    for finding in report.findings:
        lines.append(finding.render())
    if lines:
        lines.append("")
    lines.append(f"links checked: {report.links_checked}")
    lines.append(f"quoted claims checked: {report.claims_checked}")
    if report.sources:
        detail = ", ".join(f"{k} {v}" for k, v in sorted(report.sources.items()))
        lines.append(f"claim sources: {detail}")
    lines.append(f"measurement-shaped numbers seen: {report.numbers_seen}")
    expected, unverified = report.allowlist_groups()
    if expected:
        lines.append("allowlisted numbers (not expected to be traceable):")
        for key, count in expected:
            lines.append(f"  {count}x {key}")
    if unverified:
        lines.append("UNVERIFIED (allowlisted, no committed source; recorded for follow-up):")
        for key, count in unverified:
            lines.append(f"  {count}x {key}")
    if report.unused_allowlist:
        lines.append("WARNING unused allowlist rules (remove them):")
        for key in report.unused_allowlist:
            lines.append(f"  {key}")
    if report.ok:
        lines.append("RESULT: pass")
    else:
        lines.append(f"RESULT: fail ({len(report.findings)} finding(s))")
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
    report = audit(root, registry,
                   links=not args.claims_only,
                   claims=not args.links_only)
    print(render(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
