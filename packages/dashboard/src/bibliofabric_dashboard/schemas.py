"""Response and request models of the dashboard HTTP API.

These models are the contract between the FastAPI backend and the React
frontend: ``frontend/src/api/schema.d.ts`` is generated from the OpenAPI
document that FastAPI builds from them (``npm run generate``). Change a model
here, then regenerate the frontend types.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr

# --- catalog: what the clients can do -------------------------------------

type ParamType = Literal[
    "string", "integer", "number", "boolean", "string_list", "enum", "json", "date"
]


class ParamSpec(BaseModel):
    """One parameter of a client method, as the run form renders it."""

    name: str
    type: ParamType
    required: bool
    default: Any = None
    choices: list[str] = []
    """Allowed values when ``type`` is ``enum``."""
    doc: str | None = None
    """The parameter's line from the method's ``Args:`` docstring section."""
    json_schema: dict[str, Any] | None = None
    """JSON schema of a ``json`` parameter backed by a pydantic model, such as a filters model."""

    _original_choices: list[Any] = PrivateAttr(default_factory=list)
    """Internal: the literal or enum member behind every string in ``choices``."""


type ResultShape = Literal["one", "many", "page", "map", "count", "scalar"]


class MethodSpec(BaseModel):
    """One callable method of a resource or of the client itself."""

    name: str
    doc: str | None = None
    """The first paragraph of the method docstring."""
    shape: ResultShape
    """``one``: a model; ``many``: a list; ``page``: a :class:`bibliofabric.Page`;
    ``map``: a dict of id to model; ``count``: an int; ``scalar``: anything else."""
    params: list[ParamSpec]
    cacheable_per_entity: bool
    """``get`` and ``batch_get``: cached per entity, so only missing ids are fetched."""


class ResourceSpec(BaseModel):
    """One resource of a client, such as ``OpenAlexClient.works``."""

    name: str
    model: str | None
    """Dotted path of the entity model, such as ``bibliofabric.openalex.models.Work``."""
    path: str | None
    """Endpoint path relative to the client's base URL."""
    doc: str | None = None
    methods: list[MethodSpec]


class SettingField(BaseModel):
    """One field of a client's settings class."""

    name: str
    env: str
    """Environment variable that sets it, such as ``OPENALEX_API_KEY``."""
    type: ParamType
    secret: bool
    choices: list[str] | None = None
    """Allowed values when the field is an enum or a literal; ``None`` otherwise."""
    doc: str | None = None
    default: Any = None


class RunExample(BaseModel):
    """One curated example call of a client, shown as a preset in Explore."""

    label: str
    """Short name of the preset, such as ``Works by DOI``."""
    doc: str | None = None
    resource: str | None = None
    """``None`` for a method on the client itself."""
    method: str
    args: dict[str, Any] = {}


class ClientSpec(BaseModel):
    """One bibliofabric client."""

    module: str
    """Subpackage name, such as ``openalex``."""
    title: str
    """Source name, such as ``OpenAlex``."""
    client_class: str
    doc: str | None = None
    docs_url: str
    """The client's page on the bibliofabric documentation site."""
    base_url: str | None = None
    settings: list[SettingField]
    resources: list[ResourceSpec]
    client_methods: list[MethodSpec] = []
    """Methods on the client itself, such as ``OpenAlexClient.autocomplete``."""
    examples: list[RunExample] = []
    """Curated example calls, validated against this client's real methods."""


class Catalog(BaseModel):
    """Every client the dashboard can drive."""

    clients: list[ClientSpec]
    bibliofabric_version: str


# --- runs: one client call and its result --------------------------------


class RunRequest(BaseModel):
    """Call one method of one client."""

    client: str
    resource: str | None = None
    """``None`` for a method on the client itself."""
    method: str
    args: dict[str, Any] = {}
    refresh: bool = False
    """Ignore cached entities and cached results; always ask the source."""
    max_age_hours: float | None = None
    """Override the settings' cache age for this run; ``None`` uses the setting."""


class HttpExchange(BaseModel):
    """One HTTP request a run made, with its stored response."""

    id: int
    body_url: str
    """Where the dashboard serves the stored response body as received."""
    method: str
    url: str
    """The request URL with credentials removed."""
    status: int
    content_type: str | None
    size: int
    """Response body size in bytes."""
    duration_ms: int | None
    fetched_at: datetime
    reused: bool = False
    """True when an earlier run made this request and this run reused its data."""


class RunError(BaseModel):
    """Why a run failed."""

    type: str
    message: str
    status_code: int | None = None
    url: str | None = None


class CacheSummary(BaseModel):
    """How a run used the cache."""

    mode: Literal["fresh", "cached", "partial"]
    """``partial``: some entities came from the cache and the rest from the source."""
    hits: int
    misses: int


class RunItem(BaseModel):
    """One entity of a run's result, with where and when it came from."""

    key: str
    """Entity id when the model has one, otherwise the item's position."""
    data: dict[str, Any]
    """``model_dump(mode="json")`` of the entity, with bibliofabric field names."""
    fetched_at: datetime
    from_cache: bool
    http_id: int | None
    """The HTTP exchange whose response held this entity."""
    partial: bool = False
    """Fetched with ``select``: the record holds only some fields."""


class RunSummary(BaseModel):
    """One run as the history lists it."""

    id: int
    client: str
    resource: str | None
    method: str
    args: dict[str, Any]
    status: Literal["ok", "error"]
    started_at: datetime
    duration_ms: int
    item_count: int
    cache: CacheSummary


class RunResult(RunSummary):
    """A run with its first items; page through the rest with ``/api/runs/{id}/items``."""

    error: RunError | None = None
    shape: ResultShape
    model: str | None
    total: int | None = None
    """The source's own count of matches, when it reports one."""
    next_cursor: str | None = None
    """The source's cursor for the next page of a paginated (``page``) result."""
    scalar: Any = None
    """The result of a ``count`` or ``scalar`` method."""
    items: list[RunItem]
    http: list[HttpExchange]


class ItemsPage(BaseModel):
    """A slice of a run's items."""

    offset: int
    total: int
    items: list[RunItem]


# --- settings ------------------------------------------------------------


type ValueOrigin = Literal["settings", "environment", "default"]


class SettingValue(BaseModel):
    """A setting's current value and where it comes from."""

    name: str
    value: Any = None
    """The value; for a secret, ``None`` and see ``is_set`` and ``hint``."""
    is_set: bool
    hint: str | None = None
    """Last four characters of a secret."""
    origin: ValueOrigin


class ClientSettings(BaseModel):
    """Saved settings of one client."""

    module: str
    values: list[SettingValue]


class OaiRepository(BaseModel):
    """An OAI-PMH endpoint the user harvests from."""

    name: str
    endpoint: str
    metadata_prefix: str = "oai_dc"
    set_spec: str | None = None


class CanonSettings(BaseModel):
    """How bibliocanon resolves entities."""

    max_age_hours: float = 168.0
    """Reuse stored source answers younger than this; 0 always asks again."""
    rounds: int = Field(default=2, ge=1, le=5)
    timeout: float = Field(default=120.0, gt=0)
    sources: dict[str, list[str]] = {}
    """Source names per entity kind; a kind missing here uses its defaults."""


class CacheSettings(BaseModel):
    """How client runs use the cache."""

    max_age_hours: float = 168.0
    """Reuse cached entities and results younger than this; 0 disables reuse."""


class DashboardSettings(BaseModel):
    """Everything in ``settings.json`` except client values, which are per client."""

    oai_repositories: list[OaiRepository] = []
    canon: CanonSettings = CanonSettings()
    cache: CacheSettings = CacheSettings()


class SettingsUpdate(BaseModel):
    """Change client values; a ``None`` value removes the saved value."""

    values: dict[str, Any]


class StoragePaths(BaseModel):
    """Where the dashboard keeps its files."""

    data_dir: str
    settings_file: str
    cache_db: str
    canon_db: str
    http_cache_db: str = ""


class SettingsView(BaseModel):
    """Everything the settings page shows."""

    paths: StoragePaths
    dashboard: DashboardSettings
    clients: list[ClientSettings]


class OaiTestResult(BaseModel):
    """Answer of an OAI-PMH repository to the Identify verb."""

    ok: bool
    repository_name: str | None = None
    earliest_datestamp: str | None = None
    granularity: str | None = None
    error: str | None = None


class KindSources(BaseModel):
    """Sources of one entity kind: the default order and all that can answer."""

    defaults: list[str]
    available: list[str]


# --- cache and history -----------------------------------------------------


class CacheBucket(BaseModel):
    """Cached data of one client resource or one canon source."""

    scope: Literal["client", "canon"]
    name: str
    """Client module or canon source name."""
    resource: str | None = None
    entities: int
    runs: int
    http_responses: int
    bytes: int
    oldest: datetime | None
    newest: datetime | None


class CacheStats(BaseModel):
    """Everything the cache holds."""

    buckets: list[CacheBucket]
    total_bytes: int


class CacheClear(BaseModel):
    """Which cached data to delete; empty fields match everything."""

    scope: Literal["client", "canon", "all"] = "all"
    name: str | None = None
    resource: str | None = None
    older_than_hours: float | None = None


class Cleared(BaseModel):
    """How many rows a clear removed."""

    removed: int


# --- identifiers ----------------------------------------------------------


class Suggestion(BaseModel):
    """Something the dashboard can do with a pasted identifier."""

    action: Literal["canon", "run"]
    label: str
    kind: str | None = None
    """Entity kind for ``canon``."""
    pid: str | None = None
    """``scheme:value`` for ``canon``."""
    run: RunRequest | None = None


class Identified(BaseModel):
    """What a pasted string is and what to do with it."""

    text: str
    scheme: str | None
    value: str | None
    suggestions: list[Suggestion]


class IdentifyRequest(BaseModel):
    """The text pasted into the identifier box."""

    text: str


# --- canon ----------------------------------------------------------------


class CanonRequest(BaseModel):
    """Resolve identifiers of one kind into canonical entities."""

    kind: Literal["work", "person", "organization", "venue", "project"]
    ids: list[str] = Field(min_length=1, max_length=500)
    refresh: bool = False
    """Ask every source again, ignoring stored answers."""


class HarvestRequest(BaseModel):
    """Harvest an OAI-PMH repository and fuse its records."""

    endpoint: str
    metadata_prefix: str = "oai_dc"
    set_spec: str | None = None
    from_date: str | None = None
    until: str | None = None
    limit: int = Field(default=50, ge=1, le=2000)
    enrich: bool = True
    refresh: bool = False
    """Ask every source again even when a stored answer is still young enough."""


class JobStarted(BaseModel):
    """A canon job runs in the background; follow ``/api/jobs/{id}/events``."""

    job_id: str
    canon_run_id: int


class JobSummary(BaseModel):
    """One in-memory canon job as listed by ``GET /api/jobs``."""

    id: str
    label: str
    status: Literal["running", "done", "error"]
    events_count: int


class CanonRunSummary(BaseModel):
    """One canon resolution or harvest as the history lists it."""

    id: int
    kind: str
    mode: Literal["resolve", "harvest"]
    label: str
    """The identifiers asked for, or the harvested endpoint."""
    status: Literal["running", "done", "error"]
    started_at: datetime
    finished_at: datetime | None
    entity_count: int
    conflict_count: int


class EntityRow(BaseModel):
    """One fused entity in a canon run's list."""

    index: int
    kind: str
    canonical_id: str | None
    """``None`` when no source knew the identifier."""
    label: str
    """Title or name."""
    query: str | None
    """The identifier asked for, as ``scheme:value``."""
    sources: list[str]
    conflicts: int
    minor: int
    failures: int


class PairAgreement(BaseModel):
    """How often two sources agree on one field; mirrors ``bibliocanon.Agreement``."""

    left: str
    right: str
    compared: int
    agreed: int
    minor: int
    conflicted: int


class FieldAgreement(BaseModel):
    """How often the sources agree on one field across a canon run."""

    field: str
    compared: int
    """Entities on which at least two sources have a value."""
    agreed: int
    minor: int
    conflict: int
    pairs: list[PairAgreement]


class FieldCoverage(BaseModel):
    """How many entities of a canon run have a value for one field, per source."""

    field: str
    entities: int
    """Entities with a value from any source."""
    by_source: dict[str, int]
    """Entities for which the source has a value."""
    records_by_source: dict[str, int]
    """Entities for which the source has a record at all."""


class DiscrepancyRow(BaseModel):
    """One field-level disagreement in a canon run; mirrors ``bibliocanon.Discrepancy``."""

    index: int
    """The entity's index in the run."""
    label: str
    kind: str
    canonical_id: str
    field: str
    level: Literal["minor", "conflict"]
    chosen: list[str]
    chosen_value: Any = None
    values: dict[str, Any] = {}
    dissent: list[str] = []
    fix_at: dict[str, Correction] = {}
    dismissed_by: int | None = None
    """The id of the dismissal that hides this item; ``None`` when not dismissed."""


class CanonRunDetail(CanonRunSummary):
    """A canon run with its entity list, per-field agreement, and coverage."""

    entities: list[EntityRow]
    agreement: list[FieldAgreement]
    coverage: list[FieldCoverage]
    sources: list[str]
    """Every source that answered in the run, in display order."""
    active_job_id: str | None = None
    """The job still running for this run; ``None`` when the run has finished."""
    error: str | None = None
    offset: int = 0
    """Offset into the run's entity list."""
    limit: int | None = None
    """Maximum entities returned when paginated; ``None`` returns all."""


class SourceView(BaseModel):
    """One source's record behind an entity."""

    source: str
    title: str
    """Display name, such as ``Crossref``."""
    record_ids: list[str]
    fetched_at: datetime | None
    response_id: int | None
    response_url: str | None
    cached: bool
    """Answered from the store, not asked during this run."""
    record_url: str | None = None
    """The record on the source's own website, when known."""
    docs_url: str | None = None
    """The bibliofabric documentation page of the source's client, when known."""


class RuleView(BaseModel):
    """How a field's value is chosen; mirrors ``bibliocanon.RuleInfo``."""

    field: str
    strategy: str
    comparator: str | None
    comparator_doc: str | None
    order: list[str]
    follows: str | None
    custom: bool
    description: str


class UnionItem(BaseModel):
    """One merged item of a list field and the sources that listed it."""

    key: str
    value: Any
    sources: list[str]


class Correction(BaseModel):
    """Who can fix a value at a source, and where to ask; mirrors ``bibliocanon.Correction``."""

    who: str
    url: str | None = None


class FieldView(BaseModel):
    """One field of a canonical entity with everything needed to verify it."""

    name: str
    label: str
    description: str | None
    value: Any
    rule: RuleView
    chosen: list[str]
    values: dict[str, Any]
    """Each source's own value."""
    conflict: Literal["none", "minor", "conflict"]
    dissent: list[str]
    silent: list[str]
    """Sources with a record for this entity but no value for this field."""
    items: list[UnionItem] = []
    """For ``union`` fields: each merged item with the sources that listed it."""
    fix_at: dict[str, Correction] = {}
    """For each dissenting source with a known channel, where to report the fix."""
    empty: bool = False
    """``True`` when no source had a value for this field."""
    pinned: bool = False
    """``True`` when a curator pin sets this field's value."""
    pin_id: int | None = None
    """The id of the pin that set this field; ``None`` when unpinned."""


class JoinEdgeView(BaseModel):
    """Two records joined because they share an identifier."""

    left: str
    right: str
    pid: str


class AskView(BaseModel):
    """One source asked in one round; mirrors ``bibliocanon.Ask``."""

    round: int
    source: str
    pids: list[str]
    found: dict[str, list[str]]
    not_found: list[str]
    failures: list[dict[str, Any]]
    started_at: datetime
    duration_ms: int
    cached: bool
    response_ids: list[int]
    identifier_used: dict[str, str] = Field(default_factory=dict)
    """A pid mapped to the identifier the source reached it through, as a DOI
    answered through its PMCID; empty when every pid was asked for directly."""


class EntityView(BaseModel):
    """One canonical entity, fully explained."""

    index: int
    kind: str
    canonical_id: str
    label: str
    query: str | None
    identifiers: list[dict[str, str]]
    """``scheme``, ``value``, and ``url`` of each identifier."""
    sources: list[SourceView]
    fields: list[FieldView]
    links: list[dict[str, Any]]
    joins: list[JoinEdgeView]
    identity_conflicts: list[dict[str, Any]]
    possible_duplicates: list[dict[str, Any]]
    metrics: dict[str, Any]
    asks: list[AskView]
    failures: list[dict[str, Any]]
    warnings: list[CardinalityWarningView]
    """One entry per source that gave several records for this entity."""
    entity: dict[str, Any]
    """The canonical model as JSON, for copying."""


class SourceRecordView(BaseModel):
    """One stored source record: its facts and the response it came from."""

    source: str
    kind: str
    record_id: str
    fetched_at: datetime
    facts: dict[str, Any]
    links: list[dict[str, Any]]
    response: HttpExchange | None
    payload: Any = None
    """The raw HTTP body the record came from, as the client received it."""


# --- canon curation: dismissals, pins, policy, what-if, exports -------------


type DismissReason = Literal[
    "source_error", "known_difference", "not_relevant", "fixed_upstream"
]


class DismissalCreate(BaseModel):
    """Create one dismissal of a disagreement class."""

    kind: Literal["work", "person", "organization", "venue", "project"]
    field: str
    """The fused field the disagreement is about."""
    sources: list[str] = []
    """The sources the disagreement is between; empty matches any sources."""
    level: Literal["minor", "conflict"]
    """A ``conflict`` dismissal also covers ``minor`` disagreements of the same field."""
    reason: DismissReason
    note: str | None = None


class DismissalView(BaseModel):
    """One stored dismissal of a disagreement class."""

    id: int
    kind: str
    field: str
    sources: list[str]
    level: Literal["minor", "conflict"]
    reason: DismissReason
    note: str | None
    created_at: datetime | None


class PinCreate(BaseModel):
    """Create one pinned value for one field of one entity."""

    kind: Literal["work", "person", "organization", "venue", "project"]
    canonical_id: str
    field: str
    source: str | None = None
    """Take this source's value; when ``None``, ``value`` is used instead."""
    value: Any = None
    """The explicit value to set when ``source`` is ``None``."""
    note: str | None = None


class PinView(BaseModel):
    """One stored pin."""

    id: int
    kind: str
    canonical_id: str
    field: str
    source: str | None
    value: Any
    note: str | None
    created_at: datetime | None


class CardinalityWarningView(BaseModel):
    """One source gave several records for one entity; mirrors ``bibliocanon.CardinalityWarning``."""

    source: str
    count: int
    record_ids: list[str]
    merged: bool
    """``False`` when more than three records came in and only the first was used."""


class PolicySource(BaseModel):
    """One source that can answer for an entity kind, with its data license."""

    name: str
    title: str
    """Display name, such as ``Crossref``."""
    license: str | None
    """The source's documented data license; ``None`` when it documents none."""


class PolicyView(BaseModel):
    """The default fusion policy of one entity kind, as the policy editor shows it."""

    kind: str
    order: list[str]
    """The sources in fusion order: the first source with a value wins."""
    sources: list[PolicySource]
    comparison_only: list[str]
    """Sources compared but never chosen, under the default policy (always empty)."""
    allowed_licenses: list[str]
    """When set, only sources documenting one of these licenses donate values."""


class WhatIfPolicy(BaseModel):
    """A candidate fusion policy for a what-if run; every part is optional."""

    kinds: dict[str, list[str]] = {}
    """Source order per entity kind, such as ``{"work": ["openalex", "crossref"]}``."""
    fields: dict[str, list[str]] = {}
    """Source order per field, keyed ``"<kind>.<field>"``."""
    comparison_only: list[str] = []
    """Sources to compare but never choose."""
    allowed_licenses: list[str] = []
    """Only sources documenting one of these licenses donate values."""


class WhatIfRequest(BaseModel):
    """Fuse the stored records again under a candidate policy, without storing."""

    policy: WhatIfPolicy


class FusionChangeView(BaseModel):
    """One field a what-if fusion would change; mirrors ``bibliocanon.FusionChange``."""

    canonical_id: str
    field: str
    before: Any
    after: Any
    before_sources: list[str]
    after_sources: list[str]


class WhatIfResponse(BaseModel):
    """The field changes a candidate policy would make."""

    changes: list[FusionChangeView]
    entity_count: int
    """How many entities of the run the what-if compared."""
    changed_entities: int
    """How many entities would change at least one field."""


class DiscrepancyList(BaseModel):
    """The disagreements of a run, with the count of dismissed ones."""

    items: list[DiscrepancyRow]
    dismissed_count: int
    """How many disagreements of this run a stored dismissal hides."""


class CanonRecordSummary(BaseModel):
    """One stored canon source record in a paginated record listing."""

    source: str
    kind: str
    record_id: str
    fetched_at: datetime
    response_id: int | None = None
    label: str = ""


class CanonRecordList(BaseModel):
    """A filtered, paginated slice of stored canon source records."""

    items: list[CanonRecordSummary]
    total: int
    offset: int
    limit: int


class SourceAggregate(BaseModel):
    """Per-source counts across the canon store."""

    source: str
    records: int = 0
    asks: int = 0
    dismissals: int = 0
    pins: int = 0


class CanonAggregates(BaseModel):
    """Aggregate counts across the canon store computed via DuckDB."""

    sources: list[SourceAggregate]
    total_records: int
    total_asks: int
    total_dismissals: int
    total_pins: int
