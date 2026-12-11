"""Fuse the records of many bibliofabric clients into typed canonical works.

Each source adapter maps a typed client model to one
:class:`~bibliocanon.model.WorkFacts` with typed identifier links.
:func:`~bibliocanon.identity.cluster` groups records that share a ``same``
identifier, and :func:`~bibliocanon.fusion.fuse_cluster` builds one
:class:`~bibliocanon.model.Work` per cluster with per-field provenance.
:class:`~bibliocanon.resolver.WorkResolver` does all of it for a list of DOIs.
"""

from .export import to_bibtex, to_csl_json
from .fusion import (
    DEFAULT_AUTHORITY,
    DEFAULT_ORCID_AUTHORITY,
    STRATEGIES,
    FusionPolicy,
    fuse,
    fuse_cluster,
)
from .identity import Cluster, canonical_id, cluster
from .model import (
    SCHEME_RANK,
    Claim,
    ClusterLink,
    ConflictLevel,
    FieldProvenance,
    Funding,
    License,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    SourceMetrics,
    SourceRecord,
    Strategy,
    VenueRef,
    Work,
    WorkCore,
    WorkFacts,
    WorkType,
)
from .resolver import FusionResult, SourceFailure, WorkResolver
from .sources import DEFAULT_SOURCES, SOURCES, SourceSpec
from .store import Store

__all__ = [
    "DEFAULT_AUTHORITY",
    "DEFAULT_ORCID_AUTHORITY",
    "DEFAULT_SOURCES",
    "SCHEME_RANK",
    "SOURCES",
    "STRATEGIES",
    "Claim",
    "Cluster",
    "ClusterLink",
    "ConflictLevel",
    "FieldProvenance",
    "Funding",
    "FusionPolicy",
    "FusionResult",
    "License",
    "Link",
    "LinkKind",
    "OrgRef",
    "PartialDate",
    "PersonRef",
    "Pid",
    "SourceFailure",
    "SourceMetrics",
    "SourceRecord",
    "SourceSpec",
    "Store",
    "Strategy",
    "VenueRef",
    "Work",
    "WorkCore",
    "WorkFacts",
    "WorkResolver",
    "WorkType",
    "canonical_id",
    "cluster",
    "fuse",
    "fuse_cluster",
    "to_bibtex",
    "to_csl_json",
]
