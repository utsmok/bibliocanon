"""Fuse the records of many bibliofabric clients into canonical entities.

bibliocanon fuses five kinds of entity: works, persons, organizations
(funders included), venues, and projects. Each source adapter maps a typed
client model to the facts of one kind, with typed identifier links.
:func:`~bibliocanon.identity.cluster` groups records that share an
identifier and refuses merges that would join two values of a unique scheme
(two ORCID iDs, two ROR ids). :func:`~bibliocanon.fusion.fuse_cluster`
builds one canonical entity per cluster with per-field provenance, and
:func:`~bibliocanon.discrepancies.discrepancies` lists where the sources
disagree. :class:`~bibliocanon.canon.Canon` does all of it for identifiers
of any kind.
"""

from .adapters.work.openalex import bare_openalex_id, doi_map
from .affiliations import AffiliationSuggestion, suggest_affiliation_rors
from .canon import Canon, pid_for
from .curation import (
    Dismissal,
    DismissReason,
    FusionChange,
    Pin,
    apply_pins,
    compare_fusions,
    dismissed_by,
)
from .discrepancies import (
    APC_CROSS_FIELD,
    CORRECTIONS,
    Agreement,
    Correction,
    CorrectionFormat,
    Discrepancy,
    agreement,
    correction_payload,
    discrepancies,
    to_csv,
    to_markdown,
)
from .edges import EdgeObservation, MergedEdge, merge_edges
from .export import (
    SKG_IF_CONTEXT,
    to_bibtex,
    to_bibtex_many,
    to_csl_json,
    to_csl_json_many,
    to_parquet,
    to_skg_if,
)
from .fusion import RuleInfo, explain, explain_all, fuse, fuse_cluster
from .identity import Cluster, JoinEdge, canonical_id, cluster, join_evidence
from .model import (
    Affiliation,
    Amount,
    Canonical,
    CardinalityWarning,
    Claim,
    ClusterLink,
    ConflictLevel,
    DuplicateCandidate,
    EntityKind,
    Facts,
    FieldProvenance,
    Funding,
    IdentityConflict,
    License,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    Strategy,
    Topic,
    VenueRef,
)
from .organization import (
    Organization,
    OrganizationFacts,
    OrgStatus,
    OrgType,
)
from .person import Person, PersonFacts
from .project import FUNDERS, Funder, Project, ProjectFacts, award_pid
from .record import KINDS, AnyEntity, AnyFacts, SourceRecord
from .references import (
    CheckedReference,
    ReferenceCheckIssue,
    ReferenceCheckStatus,
    check_work_references,
)
from .resolver import Ask, ClientLike, Resolution, Resolver, SourceFailure
from .rules import DEFAULT_FIELD_ORDER, DEFAULT_ORDER, FusionPolicy
from .sources import SOURCES, SourceSpec
from .store import ResponseMeta, Store
from .topics import (
    TopicPair,
    association_measures,
    coassignment_counts,
    group_topics,
    normalize_label,
    spearman,
    term_key,
)
from .venue import Venue, VenueFacts, VenueType
from .versions import VersionGroup, rollup_edges, version_groups
from .work import (
    InstitutionSummary,
    Location,
    LocationKind,
    OaStatus,
    SourceMetrics,
    Work,
    WorkFacts,
    WorkRef,
    WorkType,
)

__all__ = [
    "APC_CROSS_FIELD",
    "CORRECTIONS",
    "DEFAULT_FIELD_ORDER",
    "DEFAULT_ORDER",
    "EdgeObservation",
    "FUNDERS",
    "KINDS",
    "MergedEdge",
    "SOURCES",
    "TopicPair",
    "VersionGroup",
    "Affiliation",
    "AffiliationSuggestion",
    "Agreement",
    "Amount",
    "AnyEntity",
    "AnyFacts",
    "Ask",
    "CheckedReference",
    "ClientLike",
    "Canon",
    "Canonical",
    "CardinalityWarning",
    "Claim",
    "Cluster",
    "ClusterLink",
    "ConflictLevel",
    "Correction",
    "Discrepancy",
    "DismissReason",
    "Dismissal",
    "DuplicateCandidate",
    "EntityKind",
    "Facts",
    "FieldProvenance",
    "Funder",
    "Funding",
    "FusionChange",
    "FusionPolicy",
    "IdentityConflict",
    "InstitutionSummary",
    "JoinEdge",
    "License",
    "Link",
    "Location",
    "LocationKind",
    "LinkKind",
    "OaStatus",
    "OrgRef",
    "OrgStatus",
    "OrgType",
    "Organization",
    "OrganizationFacts",
    "PartialDate",
    "Person",
    "PersonFacts",
    "PersonRef",
    "Pid",
    "Pin",
    "Project",
    "ProjectFacts",
    "Resolution",
    "Resolver",
    "ReferenceCheckIssue",
    "ReferenceCheckStatus",
    "ResponseMeta",
    "RuleInfo",
    "SourceFailure",
    "SourceMetrics",
    "SourceRecord",
    "SourceSpec",
    "Store",
    "Strategy",
    "Topic",
    "Venue",
    "VenueFacts",
    "VenueRef",
    "VenueType",
    "Work",
    "WorkFacts",
    "WorkRef",
    "WorkType",
    "agreement",
    "apply_pins",
    "association_measures",
    "award_pid",
    "bare_openalex_id",
    "canonical_id",
    "check_work_references",
    "cluster",
    "coassignment_counts",
    "compare_fusions",
    "correction_payload",
    "discrepancies",
    "dismissed_by",
    "doi_map",
    "explain",
    "explain_all",
    "fuse",
    "fuse_cluster",
    "group_topics",
    "join_evidence",
    "merge_edges",
    "normalize_label",
    "pid_for",
    "rollup_edges",
    "spearman",
    "suggest_affiliation_rors",
    "term_key",
    "to_bibtex",
    "to_bibtex_many",
    "to_csl_json",
    "to_csl_json_many",
    "to_csv",
    "to_markdown",
    "to_parquet",
    "to_skg_if",
    "version_groups",
]
