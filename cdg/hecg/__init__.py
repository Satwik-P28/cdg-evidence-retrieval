"""HECG: hierarchical evidence-preserving compression graph.

This package is the Phase 2-5 implementation of the HECG research programme.
It deliberately keeps three concerns separate:

``cdg.hecg.store``
    Physical storage.  Immutable content-addressed chunks, shared Zstandard
    dictionaries, reference-based deltas, a two-level dictionary tree, exact
    reconstruction and generation-bound receipts.

``cdg.hecg.ids``
    Knowledge addressing.  Compact semantic identifiers (lexical,
    hierarchical k-means, residual/product quantised, learned) are kept
    distinct from immutable cryptographic evidence identifiers.

``cdg.hecg.navigator`` / ``cdg.hecg.policy``
    Learned query-to-path routing and budgeted evidence acquisition with
    explicit dependency costs and fallback.

Nothing in this package claims a novelty result.  Measurements produced by the
benchmarks are development-tier and are labelled as such in the artifacts.
"""

from __future__ import annotations

from .store import (
    ChunkRecord,
    DictionaryRecord,
    DocumentRecord,
    GroupRecord,
    HierarchicalStore,
    StoreConfig,
    estimate_dictionary_dependency_depth,
)
from .ids import (
    HashedTfidfEmbedder,
    HierarchicalSemanticIds,
    IdentifierReport,
    ProductQuantizer,
    ResidualVectorQuantizer,
    count_identifier_tokens,
    evidence_identifier,
    lexical_identifier,
    random_identifier,
)
from .navigator import (
    ContrastiveRouter,
    GradientBoostedRouter,
    HierarchicalRouter,
    LogisticRouter,
    MLPRouter,
    RouterReport,
    evaluate_router,
    train_router,
)
from .policy import (
    Candidate,
    EvidencePolicy,
    PolicyResult,
    brute_force_optimum,
    greedy_select,
)

__all__ = [
    "ChunkRecord",
    "DictionaryRecord",
    "DocumentRecord",
    "GroupRecord",
    "HierarchicalStore",
    "StoreConfig",
    "estimate_dictionary_dependency_depth",
    "HashedTfidfEmbedder",
    "HierarchicalSemanticIds",
    "IdentifierReport",
    "ProductQuantizer",
    "ResidualVectorQuantizer",
    "count_identifier_tokens",
    "evidence_identifier",
    "lexical_identifier",
    "random_identifier",
    "ContrastiveRouter",
    "GradientBoostedRouter",
    "HierarchicalRouter",
    "LogisticRouter",
    "MLPRouter",
    "RouterReport",
    "evaluate_router",
    "train_router",
    "Candidate",
    "EvidencePolicy",
    "PolicyResult",
    "brute_force_optimum",
    "greedy_select",
]
