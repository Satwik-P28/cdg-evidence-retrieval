"""R214 mechanism 3: compositional boundary states.

Byte compression and tokenization have different boundaries.  When a compressed frame is
stored as copy/literal fragments, only the fragments whose edges fall inside a token need
repair; every complete interior token can be reused.  R211 measured that only ~9-10% of
copy boundaries fall strictly inside a token, so most fragments are token-clean.

What this module provides:

* `compose_tokens(fragments)`: exact token stream of the concatenation, from per-fragment
  tokens plus boundary repairs.  Handles empty fragments, punctuation-only fragments,
  repeated fragments, and a single token crossing several fragment boundaries.
* `compose(fragments)`: the bytes (trivially their concatenation, included so the
  token path is never confused with a byte path).
* `measure_reuse(fragments, stored)`: how many tokens can be reused unchanged and how
  many must be repaired at a boundary.

Associativity is tested, not assumed: grouping adjacent fragments and composing the
groups must produce the same token stream.
"""
import re
from collections import Counter

TOKEN_RE = re.compile(rb"[A-Za-z0-9_]+")


def tokenize(raw):
    return [(m.start(), m.end(), m.group().lower()) for m in TOKEN_RE.finditer(raw)]


def compose(fragments):
    return b"".join(fragments)


def compose_tokens(fragments):
    """Token bytes of b"".join(fragments), reusing per-fragment tokens.

    `carry` is a token run that ends exactly at a fragment boundary.  It is only extended
    when the *next non-empty* fragment begins with a token character, so a separator-only
    fragment correctly terminates it.
    """
    out = []
    carry = b""
    carry_active = False
    for fragment in fragments:
        if not fragment:
            continue                       # no bytes, so adjacency is unchanged
        toks = tokenize(fragment)
        if not toks:
            if carry:
                out.append(carry)
            carry, carry_active = b"", False
            continue
        first_starts = toks[0][0] == 0
        last_ends = toks[-1][1] == len(fragment)
        merged = carry_active and first_starts
        if merged:
            carry += toks[0][2]
            rest = toks[1:]
        else:
            if carry:
                out.append(carry)
            carry, carry_active = b"", False
            rest = toks
        if rest:
            if merged:
                # the merged run is now complete: more tokens follow in this fragment
                out.append(carry)
                carry = b""
            for _s, _e, token in rest[:-1]:
                out.append(token)
            _s, _e, token = rest[-1]
            if last_ends:
                carry, carry_active = token, True
            else:
                out.append(token)
                carry, carry_active = b"", False
        else:
            # the whole fragment is one merged run; it stays open only if the fragment
            # ends at a token character
            carry_active = last_ends
            if not carry_active:
                if carry:
                    out.append(carry)
                carry = b""
    if carry:
        out.append(carry)
    return out


def boundary_report(fragments):
    """Which joins cut a token, and how much repair that needs."""
    total_tokens = 0
    cut_joins = 0
    clean_joins = 0
    for fragment in fragments:
        total_tokens += len(tokenize(fragment))
    joined = compose(fragments)
    stream = [t[2] for t in tokenize(joined)]
    for i in range(len(fragments) - 1):
        left, right = fragments[i], fragments[i + 1]
        if not left or not right:
            continue
        cut = (left[-1:].isalnum() or left[-1:] == b"_") and \
              (right[:1].isalnum() or right[:1] == b"_")
        if cut:
            cut_joins += 1
        else:
            clean_joins += 1
    return dict(fragments=len(fragments), per_fragment_tokens=total_tokens,
                joined_tokens=len(stream), cut_joins=cut_joins, clean_joins=clean_joins,
                cut_share=cut_joins / (cut_joins + clean_joins) if (cut_joins + clean_joins) else 0.0)


def measure_reuse(fragments, stored_tokens):
    """Reuse cost for a fragment stream whose tokens were persisted.

    `stored_tokens[i]` is the token list of fragment i.  Returns how many stored tokens
    survive unchanged and how many positions the boundary repair has to merge.
    """
    if len(fragments) != len(stored_tokens):
        raise ValueError("fragment/token mismatch")
    for fragment, toks in zip(fragments, stored_tokens):
        if [t[2] for t in toks] != [t[2] for t in tokenize(fragment)]:
            raise ValueError("stored tokens do not match the fragment")
    total = sum(len(t) for t in stored_tokens)
    composed = compose_tokens(fragments)
    if composed != [t[2] for t in tokenize(compose(fragments))]:
        raise ValueError("composition disagrees with retokenization")
    stored_bag = Counter(t[2] for toks in stored_tokens for t in toks)
    reused = sum((stored_bag & Counter(composed)).values())
    repaired = total - reused
    return dict(stored_tokens=total, composed_tokens=len(composed),
                tokens_reused=reused, boundary_repaired_tokens=repaired,
                repair_share=repaired / total if total else 0.0)
