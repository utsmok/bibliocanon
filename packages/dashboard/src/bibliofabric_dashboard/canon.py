"""Canon service: resolve and harvest jobs over one :class:`bibliocanon.Store`.

Everything canon keeps lives in ``canon.sqlite``: the store's own tables
(responses, records, links, asks) plus the ``canon_runs`` table this module
creates. A run keeps the resolutions JSON (entities, asks, failures, query),
so run history and entity views reopen without the network. Entity views are
computed on request from the stored run plus the store, and explain every
canonical field: its rule, each source's own value, the chosen sources, the
conflict level, the dissenting and silent sources, the merged items of union
fields, the joins that connected the records, and where to report a fix.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import json
import logging
import sqlite3
import threading
import zlib
from collections.abc import Collection, Iterable, Mapping, Sequence
from contextlib import AsyncExitStack, suppress
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, Literal, cast

import duckdb
from bibliofabric import BaseApiClient
from pydantic import TypeAdapter

from bibliocanon import (
    CORRECTIONS,
    KINDS,
    SOURCES,
    Ask,
    Canon,
    ConflictLevel,
    EntityKind,
    Pid,
    SourceFailure,
    SourceRecord,
    SourceSpec,
    Strategy,
    agreement,
    apply_pins,
    discrepancies as find_discrepancies,
    dismissed_by,
    explain_all,
    join_evidence,
    pid_for,
    to_bibtex,
    to_csl_json,
)
from bibliocanon.curation import Dismissal, Pin
from bibliocanon.discrepancies import Discrepancy
from bibliocanon.export import to_skg_if
from bibliocanon.fusion import RuleInfo, rules_of
from bibliocanon.harvest import REQUESTS_PER_SECOND, OaiSettings
from bibliocanon.model import Canonical
from bibliocanon.record import AnyEntity
from bibliocanon.rules import (
    DEFAULT_ORDER,
    SOURCE_LICENSES,
    FusionPolicy,
    display_name,
)
from bibliocanon.store import ResponseMeta, Store
from bibliocanon.work import Work

from .cache import _compact_sqlite, bypass_http_cache
from .exports import _sql_escape
from .jobs import MAX_INFLIGHT_CANON_JOBS, Job, JobRegistry
from .pool import ClientPool, observe_cache_hits, redact_url
from .registry import find_client_class
from .schemas import (
    AskView,
    CacheBucket,
    CacheClear,
    CanonAggregates,
    CanonRecordList,
    CanonRecordSummary,
    CanonRequest,
    CanonRunDetail,
    CanonRunSummary,
    CanonSettings,
    CardinalityWarningView,
    Correction,
    DiscrepancyList,
    DiscrepancyRow,
    DismissalCreate,
    DismissalView,
    EntityRow,
    EntityView,
    FieldAgreement,
    FieldCoverage,
    FieldView,
    FusionChangeView,
    HarvestRequest,
    HttpExchange,
    JobStarted,
    JoinEdgeView,
    KindSources,
    PairAgreement,
    PinCreate,
    PinView,
    PolicySource,
    PolicyView,
    RuleView,
    SourceAggregate,
    SourceRecordView,
    SourceView,
    UnionItem,
    WhatIfPolicy,
    WhatIfResponse,
)
from .security import SafeOaiHttpClient

logger = logging.getLogger(__name__)

DEFAULT_RUN_MAX_ROWS = 200
"""Maximum number of finished rows retained in ``canon_runs``."""
DEFAULT_RUN_MAX_AGE_DAYS = 90.0
"""Maximum age in days for finished rows retained in ``canon_runs``."""
DEFAULT_RUN_MAX_BYTES = 200 * 1024 * 1024
"""Maximum total compressed ``result`` blob bytes retained in ``canon_runs``."""


class TooManyJobsError(RuntimeError):
    """Raised when ``MAX_INFLIGHT_CANON_JOBS`` are already running."""


_CANON_RUNS = """
CREATE TABLE IF NOT EXISTS canon_runs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    mode TEXT NOT NULL,
    label TEXT NOT NULL,
    request TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    entity_count INTEGER NOT NULL,
    conflict_count INTEGER NOT NULL,
    result BLOB
);
"""

_RESOLVER_URLS: dict[str, str] = {
    "doi": "https://doi.org/",
    "orcid": "https://orcid.org/",
    "ror": "https://ror.org/",
    "issn": "https://portal.issn.org/resource/ISSN/",
    "wikidata": "https://www.wikidata.org/wiki/",
    "openalex": "https://openalex.org/",
    "pmid": "https://pubmed.ncbi.nlm.nih.gov/",
    "pmcid": "https://www.ncbi.nlm.nih.gov/pmc/articles/",
    "arxiv": "https://arxiv.org/abs/",
    "isni": "https://isni.org/isni/",
    "viaf": "https://viaf.org/viaf/",
    "gnd": "https://d-nb.info/gnd/",
}

_SOURCE_TITLES: dict[str, str] = {
    "crossref": "Crossref",
    "datacite": "DataCite",
    "openalex": "OpenAlex",
    "openaire": "OpenAIRE",
    "europepmc": "Europe PMC",
    "opencitations": "OpenCitations",
    "orcid": "ORCID",
    "ror": "ROR",
    "wikidata": "Wikidata",
    "issn": "ISSN Portal",
    "doaj": "DOAJ",
    "nihreporter": "NIH RePORTER",
    "ukrigtr": "UKRI Gateway to Research",
    "nsfawards": "NSF Award Search",
    "oai": "OAI-PMH repository",
}


@cache
def _field_docs(kind: EntityKind) -> dict[str, str]:
    """Attribute docstrings of the kind's canonical model, parsed from source.

    The canonical models do not enable ``use_attribute_docstrings``, so the
    docstrings are read from the class source of every module that defines
    the model or one of its field-carrying base classes.
    """
    docs: dict[str, str] = {}
    seen_modules: set[str] = set()
    for cls in KINDS[kind].canonical.__mro__:
        module = inspect.getmodule(cls)
        if module is None or module.__name__ in seen_modules:
            continue
        seen_modules.add(module.__name__)
        if module.__name__.endswith(".model") or not hasattr(module, "__file__"):
            continue
        try:
            tree = ast.parse(inspect.getsource(module))
        except OSError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            body = node.body
            for position, statement in enumerate(body[:-1]):
                targets: list[ast.expr]
                if isinstance(statement, ast.AnnAssign):
                    targets = [statement.target]
                elif isinstance(statement, ast.Assign):
                    targets = list(statement.targets)
                else:
                    continue
                following = body[position + 1]
                if (
                    isinstance(following, ast.Expr)
                    and isinstance(following.value, ast.Constant)
                    and isinstance(following.value.value, str)
                ):
                    for target in targets:
                        if isinstance(target, ast.Name):
                            docs[target.id] = following.value.value
    return docs


@cache
def _docs_urls() -> dict[str, str]:
    """The bibliofabric documentation page of every source with a client."""
    urls: dict[str, str] = {}
    for specs in SOURCES.values():
        for spec in specs.values():
            parts = spec.client.__module__.split(".")
            if parts[0] == "bibliofabric" and len(parts) > 1:
                urls.setdefault(
                    spec.name, f"https://utsmok.github.io/bibliofabric/{parts[1]}/"
                )
    return urls


def _pid_url(scheme: str, value: str) -> str | None:
    """The resolver URL of one identifier; ``raid`` values already are URLs."""
    if scheme == "raid":
        return value
    prefix = _RESOLVER_URLS.get(scheme)
    return None if prefix is None else prefix + value


def _record_url(
    source: str, records: list[SourceRecord], entity: Canonical
) -> str | None:
    """The record on the source's own website, when the ids name one."""
    if source in {"crossref", "datacite"}:
        doi = entity.pid("doi")
        return None if doi is None else f"https://doi.org/{doi}"
    if source == "openalex":
        openalex = entity.pid("openalex")
        return None if openalex is None else f"https://openalex.org/{openalex}"
    if source == "orcid":
        orcid = entity.pid("orcid")
        return None if orcid is None else f"https://orcid.org/{orcid}"
    if source == "ror":
        ror = entity.pid("ror")
        return None if ror is None else f"https://ror.org/{ror}"
    if source == "wikidata":
        qid = entity.pid("wikidata")
        return None if qid is None else f"https://www.wikidata.org/wiki/{qid}"
    if source == "issn" and records:
        return f"https://portal.issn.org/resource/ISSN/{records[0].record_id}"
    return None


def _source_order(kind: EntityKind, sources: Iterable[str]) -> list[str]:
    """Sources in display order: the kind's default order first, the rest after."""
    present = set(sources)
    known = [source for source in DEFAULT_ORDER.get(kind, ()) if source in present]
    rest = sorted(present - set(known))
    return known + rest


def _entity_label(entity: Canonical) -> str:
    """Title or name of an entity, from its fused value (a pin included)."""
    for field_name in ("title", "name"):
        value = getattr(entity, field_name, None)
        if isinstance(value, str) and value:
            return value
    return entity.canonical_id


def _field_label(name: str) -> str:
    """A human-readable label for a canonical field name."""
    return name.replace("_", " ").capitalize()


def _item_key_str(key: Any) -> str:
    return json.dumps(key, sort_keys=True, default=str)


@cache
def _type_adapter(annotation: Any) -> TypeAdapter:
    """One cached adapter per annotation; building one is expensive."""
    return TypeAdapter(annotation)


def _validate_entity(data: dict[str, Any]) -> Canonical:
    """Rebuild one stored entity of its kind."""
    kind = EntityKind(data["kind"])
    return KINDS[kind].canonical.model_validate(data)


def _rule_view(info: RuleInfo) -> RuleView:
    return RuleView(
        field=info.field,
        strategy=info.strategy.value,
        comparator=info.comparator,
        comparator_doc=info.comparator_doc,
        order=list(info.order),
        follows=info.follows,
        custom=info.custom,
        description=info.description,
    )


def _ask_view(ask: Ask) -> AskView:
    return AskView(
        round=ask.round,
        source=ask.source,
        pids=[str(pid) for pid in ask.pids],
        found=dict(ask.found),
        not_found=[str(pid) for pid in ask.not_found],
        failures=[failure.model_dump(mode="json") for failure in ask.failures],
        started_at=ask.started_at,
        duration_ms=ask.duration_ms,
        cached=ask.cached,
        response_ids=list(ask.response_ids),
        identifier_used=dict(ask.identifier_used),
    )


def _ask_view_from_json(data: dict[str, Any]) -> AskView:
    """Rebuild an ask view from its stored JSON (``Ask.model_dump``)."""
    return _ask_view(Ask.model_validate(data))


def _http_exchange(meta: ResponseMeta) -> HttpExchange:
    return HttpExchange(
        id=meta.id,
        body_url=f"/api/canon/responses/{meta.id}",
        method=meta.method,
        url=redact_url(meta.url),
        status=meta.status,
        content_type=meta.content_type,
        size=meta.size,
        duration_ms=None,
        fetched_at=meta.fetched_at,
    )


def _union_items(
    kind: EntityKind,
    name: str,
    provenance_values: dict[str, Any],
    merged: list[Any],
) -> list[UnionItem]:
    """Each merged item of a union field with the sources that listed it.

    The rule's key function decides which raw items are one merged item; a
    custom fuser without a key (work authors) stores each source's items in
    its own reduced shape, so a source matches when any of its raw values
    shares a key with the merged item.
    """
    rule = rules_of(KINDS[kind].facts)[name]
    annotation = KINDS[kind].facts.model_fields[name].annotation
    if annotation is None:
        raise TypeError(f"{kind}.{name} has no field annotation")
    adapter = _type_adapter(annotation)

    def item_keys(item: Any) -> set[str]:
        ids: set[str] = set()
        try:
            typed = adapter.validate_python(item)
        except ValueError:
            typed = None
        for candidate in [typed] if typed is not None else []:
            if rule.key is not None:
                with suppress(ValueError):
                    ids.add(_item_key_str(rule.key(candidate)))
            ids.add(_item_key_str(candidate))
        if isinstance(item, str):
            ids.add(item)
        elif isinstance(item, dict):
            for field in ("orcid", "name", "raw", "value"):
                text = item.get(field)
                if isinstance(text, str) and text:
                    ids.add(text)
        return ids

    listed: dict[str, set[str]] = {}
    for source, items in provenance_values.items():
        keys: set[str] = set()
        for item in items:
            keys |= item_keys(item)
        listed[source] = keys
    out: list[UnionItem] = []
    for item in merged:
        keys = item_keys(item)
        sources = [source for source, known in listed.items() if keys & known]
        out.append(
            UnionItem(
                key=min(keys) if keys else "",
                value=item,
                sources=sources,
            )
        )
    return out


def _field_view(
    kind: EntityKind,
    name: str,
    entity: Canonical,
    dumped: dict[str, Any],
    info: RuleInfo,
    pin_ids: dict[str, int],
) -> FieldView:
    """One canonical field with rule, provenance, dissent, and silence.

    ``dumped`` is the entity's ``model_dump`` computed once for the view;
    ``pin_ids`` maps each pinned field to its pin's id.
    """
    value = dumped.get(name)
    entry = entity.provenance.get(name)
    pinned = entry is not None and entry.pinned
    values: dict[str, Any] = dict(entry.values) if entry is not None else {}
    chosen = list(entry.chosen) if entry is not None else []
    dissent = list(entry.dissent) if entry is not None else []
    silent = [source for source in entity.records if source not in values]
    items: list[UnionItem] = []
    if info.strategy is Strategy.UNION and isinstance(value, list):
        items = _union_items(kind, name, values, value)
    fix_at: dict[str, Correction] = {
        source: Correction(who=known.who, url=known.url)
        for source, known in CORRECTIONS.items()
        if source in dissent
    }
    return FieldView(
        name=name,
        label=_field_label(name),
        description=_field_docs(kind).get(name),
        value=value,
        rule=_rule_view(info),
        chosen=chosen,
        values=values,
        conflict="none" if entry is None else entry.conflict.value,
        dissent=dissent,
        silent=silent,
        items=items,
        fix_at=fix_at,
        empty=value is None or value == [],
        pinned=pinned,
        pin_id=pin_ids.get(name) if pinned else None,
    )


def _agreement(entities: list[Canonical]) -> list[FieldAgreement]:
    """Per-field agreement counts across the entities of a run."""
    pairs = agreement(entities)
    by_field: dict[str, list[PairAgreement]] = {}
    for pair in pairs:
        by_field.setdefault(pair.field, []).append(
            PairAgreement(
                left=pair.left,
                right=pair.right,
                compared=pair.compared,
                agreed=pair.agreed,
                minor=pair.minor,
                conflicted=pair.conflicted,
            )
        )
    counts: dict[str, tuple[int, int, int, int]] = {}
    for entity in entities:
        for name, entry in entity.provenance.items():
            if len(entry.values) < 2:  # noqa: PLR2004
                continue
            compared, agreed, minor, conflict = counts.get(name, (0, 0, 0, 0))
            compared += 1
            if entry.conflict is ConflictLevel.NONE:
                agreed += 1
            elif entry.conflict is ConflictLevel.MINOR:
                minor += 1
            else:
                conflict += 1
            counts[name] = (compared, agreed, minor, conflict)
    rows: list[FieldAgreement] = []
    for name in sorted(set(counts) | set(by_field)):
        compared, agreed, minor, conflict = counts.get(name, (0, 0, 0, 0))
        rows.append(
            FieldAgreement(
                field=name,
                compared=compared,
                agreed=agreed,
                minor=minor,
                conflict=conflict,
                pairs=by_field.get(name, []),
            )
        )
    return rows


def _coverage(entities: list[Canonical]) -> list[FieldCoverage]:
    """Per-field value and record counts across the entities of a run."""
    fields: dict[str, tuple[int, dict[str, int], dict[str, int]]] = {}
    for entity in entities:
        for name, entry in entity.provenance.items():
            counts, by_source, records_by_source = fields.setdefault(name, (0, {}, {}))
            counts += 1
            for source in entry.values:
                by_source[source] = by_source.get(source, 0) + 1
            for source in entity.records:
                records_by_source[source] = records_by_source.get(source, 0) + 1
            fields[name] = (counts, by_source, records_by_source)
    return [
        FieldCoverage(
            field=name,
            entities=counts,
            by_source=by_source,
            records_by_source=records_by_source,
        )
        for name, (counts, by_source, records_by_source) in sorted(fields.items())
    ]


def _discrepancy_rows(
    resolutions: list[dict[str, Any]],
    entities: list[Canonical],
    items: list[Discrepancy],
    dismissals: Collection[Dismissal] = (),
) -> list[DiscrepancyRow]:
    """Discrepancies with the entity's index and label from the run.

    ``entities`` holds the validated entity of each resolution with one, in
    the same order; ``items`` is grouped by canonical id once, so no entity
    scans every item. Each row carries the id of the dismissal that matches
    it, so the route can hide dismissed rows and count them.
    """
    by_id: dict[str, list[Discrepancy]] = {}
    for item in items:
        if item.level is not ConflictLevel.NONE:
            by_id.setdefault(item.canonical_id, []).append(item)
    rows: list[DiscrepancyRow] = []
    entity_index = 0
    for index, resolution in enumerate(resolutions):
        if resolution["entity"] is None:
            continue
        entity = entities[entity_index]
        entity_index += 1
        label = _entity_label(entity)
        for item in by_id.get(entity.canonical_id, []):
            fix_at = {
                source: Correction(who=known.who, url=known.url)
                for source, known in item.fix_at.items()
            }
            match = dismissed_by(item, dismissals) if dismissals else None
            rows.append(
                DiscrepancyRow(
                    index=index,
                    label=label,
                    kind=str(item.kind),
                    canonical_id=item.canonical_id,
                    field=item.field,
                    # NONE items never enter the grouped map, so this is
                    # always "minor" or "conflict".
                    level=cast(Literal["minor", "conflict"], item.level.value),
                    chosen=list(item.chosen),
                    chosen_value=item.chosen_value,
                    values=dict(item.values),
                    dissent=list(item.dissent),
                    fix_at=fix_at,
                    dismissed_by=None if match is None else _stored_id(match),
                )
            )
    return rows


def _stored_id(item: Dismissal | Pin) -> int:
    """The row id the store assigned; ``Store`` always sets it when it returns one."""
    return item.id if item.id is not None else 0


def _dismissal_view(item: Dismissal) -> DismissalView:
    return DismissalView(
        id=_stored_id(item),
        kind=str(item.kind),
        field=item.field,
        sources=list(item.sources),
        level=cast(Literal["minor", "conflict"], item.level.value),
        reason=item.reason,
        note=item.note,
        created_at=item.created_at,
    )


def _pin_view(item: Pin) -> PinView:
    return PinView(
        id=_stored_id(item),
        kind=str(item.kind),
        canonical_id=item.canonical_id,
        field=item.field,
        source=item.source,
        value=item.value,
        note=item.note,
        created_at=item.created_at,
    )


def _warning_views(entity: Canonical) -> list[CardinalityWarningView]:
    """Each cardinality warning of an entity, as the entity view shows it."""
    return [
        CardinalityWarningView(
            source=warning.source,
            count=warning.count,
            record_ids=list(warning.record_ids),
            merged=warning.merged,
        )
        for warning in entity.warnings
    ]


_EXPORT_FORMATS = ("bibtex", "csl", "skg-if")

_EXPORT_MEDIA_TYPES = {
    "bibtex": "application/x-bibtex",
    "csl": "application/vnd.citationstyles.csl+json",
    "skg-if": "application/ld+json",
}

_EXPORT_EXTENSIONS = {"bibtex": "bib", "csl": "json", "skg-if": "jsonld"}


def _export(fmt: str, entities: list[AnyEntity]) -> tuple[str, str, str]:
    """Render entities as a download body with its media type and file extension."""
    if fmt not in _EXPORT_FORMATS:
        raise ValueError(f"format must be one of {', '.join(_EXPORT_FORMATS)}")
    if fmt == "bibtex":
        _require_works(fmt, entities)
        body = "\n".join(to_bibtex(cast("Work", entity)) for entity in entities)
    elif fmt == "csl":
        _require_works(fmt, entities)
        body = json.dumps(
            [to_csl_json(cast("Work", entity)) for entity in entities],
            ensure_ascii=False,
            indent=2,
        )
    else:
        body = json.dumps(to_skg_if(entities), ensure_ascii=False, indent=2)
    return body, _EXPORT_MEDIA_TYPES[fmt], _EXPORT_EXTENSIONS[fmt]


def _require_works(fmt: str, entities: list[AnyEntity]) -> None:
    """Reject BibTeX and CSL-JSON exports of anything but works."""
    if any(entity.KIND is not EntityKind.WORK for entity in entities):
        raise ValueError(f"{fmt} exports hold works only")


class CanonService:
    """Resolve and harvest identifiers, and explain every stored entity.

    One instance serves the whole app; ``Store`` and the ``canon_runs``
    connection stay open for the app's lifetime.
    """

    def __init__(self, db_path: str | Path, pool: ClientPool | None = None) -> None:
        self._db_path = Path(db_path)
        self._db_lock = threading.RLock()
        self.store = Store(db_path)
        self._pool = pool
        # check_same_thread=False: routes call from worker threads; every
        # access stays behind ``self._db_lock``.
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        with self._db_lock:
            self.db.execute("PRAGMA busy_timeout = 5000")
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute(_CANON_RUNS)
            self.db.commit()
            with suppress(OSError):
                Path(db_path).chmod(0o600)
            # Run rows left 'running' by a crash or restart can never finish.
            self.db.execute(
                "UPDATE canon_runs SET status = 'error',"
                " error = 'interrupted by restart',"
                " finished_at = ? WHERE status = 'running'",
                (datetime.now(UTC).isoformat(),),
            )
            self.db.commit()
            self._prune_runs()
        self.jobs = JobRegistry()
        self._active_jobs: dict[int, str] = {}

    def close(self) -> None:
        """Close the store and the run database."""
        with self._db_lock:
            self.store.close()
            self.db.close()

    # -- run storage ---------------------------------------------------------

    def _prune_runs(
        self,
        *,
        max_rows: int = DEFAULT_RUN_MAX_ROWS,
        max_age_days: float = DEFAULT_RUN_MAX_AGE_DAYS,
        max_bytes: int = DEFAULT_RUN_MAX_BYTES,
    ) -> int:
        """Prune old or oversized finished ``canon_runs`` rows."""
        cutoff = (datetime.now(UTC) - timedelta(days=max_age_days)).isoformat()
        removed = 0
        with self._db_lock:
            cursor = self.db.execute(
                "DELETE FROM canon_runs WHERE status != 'running' AND started_at < ?",
                (cutoff,),
            )
            removed += max(0, cursor.rowcount)
            cursor = self.db.execute(
                "DELETE FROM canon_runs WHERE status != 'running'"
                " AND id NOT IN ("
                "  SELECT id FROM canon_runs ORDER BY id DESC LIMIT ?"
                " )",
                (max_rows,),
            )
            removed += max(0, cursor.rowcount)
            total_row = self.db.execute(
                "SELECT COALESCE(SUM(LENGTH(result)), 0) FROM canon_runs"
            ).fetchone()
            total_bytes = int(total_row[0]) if total_row is not None else 0
            if total_bytes > max_bytes:
                rows = self.db.execute(
                    "SELECT id, COALESCE(LENGTH(result), 0) FROM canon_runs"
                    " WHERE status != 'running' AND result IS NOT NULL"
                    " ORDER BY id ASC"
                ).fetchall()
                drop_ids: list[int] = []
                for row in rows:
                    if total_bytes <= max_bytes:
                        break
                    drop_ids.append(int(row[0]))
                    total_bytes -= int(row[1])
                if drop_ids:
                    placeholders = ", ".join("?" * len(drop_ids))
                    cursor = self.db.execute(
                        f"DELETE FROM canon_runs WHERE id IN ({placeholders})",
                        drop_ids,
                    )
                    removed += max(0, cursor.rowcount)
            self.db.commit()
        return removed

    def _start_run(self, kind: str, mode: str, label: str, request: str) -> int:
        with self._db_lock:
            cursor = self.db.execute(
                "INSERT INTO canon_runs (kind, mode, label, request, status,"
                " started_at, entity_count, conflict_count)"
                " VALUES (?, ?, ?, ?, 'running', ?, 0, 0)",
                (kind, mode, label, request, datetime.now(UTC).isoformat()),
            )
            self.db.commit()
            row_id = cursor.lastrowid
        if row_id is None:
            raise RuntimeError("SQLite returned no row id for the inserted run")
        return row_id

    def _store_result(
        self,
        run_id: int,
        resolutions: list[dict[str, Any]],
        *,
        error: str | None = None,
    ) -> None:
        """Write the resolutions of a finished run into its row."""
        conflicts = 0
        for resolution in resolutions:
            if resolution["entity"] is not None:
                entity = _validate_entity(resolution["entity"])
                conflicts += len(entity.conflicts())
        blob = zlib.compress(
            json.dumps(resolutions, ensure_ascii=False, sort_keys=True).encode()
        )
        with self._db_lock:
            self.db.execute(
                "UPDATE canon_runs SET status = ?, error = ?, finished_at = ?,"
                " entity_count = ?, conflict_count = ?, result = ? WHERE id = ?",
                (
                    "error" if error is not None else "done",
                    error,
                    datetime.now(UTC).isoformat(),
                    sum(1 for r in resolutions if r["entity"] is not None),
                    conflicts,
                    blob,
                    run_id,
                ),
            )
            self.db.commit()
            self._prune_runs()

    def _run_row(self, run_id: int) -> dict[str, Any]:
        with self._db_lock:
            row = self.db.execute(
                "SELECT id, kind, mode, label, status, started_at, finished_at,"
                " entity_count, conflict_count, error, result"
                " FROM canon_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"no canon run with id {run_id}")
        return {
            "id": row[0],
            "kind": row[1],
            "mode": row[2],
            "label": row[3],
            "status": row[4],
            "started_at": datetime.fromisoformat(row[5]),
            "finished_at": datetime.fromisoformat(row[6]) if row[6] else None,
            "entity_count": row[7],
            "conflict_count": row[8],
            "error": row[9],
            "result": row[10],
        }

    def _resolutions(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        """The stored resolutions of a run; empty while it is still running."""
        if row["result"] is None:
            return []
        return json.loads(zlib.decompress(row["result"]))

    def _summary(self, row: dict[str, Any]) -> CanonRunSummary:
        return CanonRunSummary(
            id=row["id"],
            kind=row["kind"],
            mode=row["mode"],
            label=row["label"],
            status=row["status"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            entity_count=row["entity_count"],
            conflict_count=row["conflict_count"],
        )

    # -- jobs ----------------------------------------------------------------

    async def _pooled_clients(
        self,
        stack: AsyncExitStack,
        kinds: Iterable[EntityKind],
        sources: Mapping[EntityKind, Sequence[str]],
    ) -> dict[str, Any]:
        """The pool's clients for the sources the job's resolvers may ask.

        Each borrowed client stays open for the job; it closes with the pool,
        so the rate limiter state survives across jobs. A source is left out
        when its spec builds a different client than the catalog's module
        client (works ask the scholarly Wikidata endpoint), and when the
        catalog has no client for it at all; the resolver then builds and
        closes its own per ask.
        """
        if self._pool is None:
            return {}
        askers: dict[str, list[SourceSpec]] = {}
        for kind in kinds:
            known = SOURCES[kind]
            names = sources.get(kind)
            specs = (
                [known[name] for name in names]
                if names is not None
                else [spec for spec in known.values() if spec.default]
            )
            for spec in specs:
                askers.setdefault(spec.name, []).append(spec)
        clients: dict[str, Any] = {}
        for name, specs in askers.items():
            try:
                client_cls = find_client_class(name)[1]
            except LookupError:
                continue
            if all(spec.client is client_cls for spec in specs):
                clients[name] = await stack.enter_async_context(self._pool.borrow(name))
        if any(spec.agencies for specs in askers.values() for spec in specs):
            # The resolver routes DOIs through this one; the pool's module
            # is ``doi``, the resolver's mapping key is ``doi.org``.
            clients["doi.org"] = await stack.enter_async_context(
                self._pool.borrow("doi")
            )
        return clients

    def _source_map(self, settings: CanonSettings) -> dict[EntityKind, list[str]]:
        """The settings' source names per kind, validated against the registry."""
        sources: dict[EntityKind, list[str]] = {}
        for kind_name, names in settings.sources.items():
            kind = EntityKind(kind_name)
            known = SOURCES[kind]
            unknown = [name for name in names if name not in known]
            if unknown:
                raise ValueError(
                    f"unknown {kind} sources: {', '.join(sorted(unknown))}"
                )
            sources[kind] = list(names)
        return sources

    def start_resolve(
        self, request: CanonRequest, settings: CanonSettings
    ) -> JobStarted:
        """Create the canon run row and submit the resolve job."""
        if self.jobs.active_count() >= MAX_INFLIGHT_CANON_JOBS:
            raise TooManyJobsError(
                f"at most {MAX_INFLIGHT_CANON_JOBS} canon jobs may run at once"
            )
        kind = EntityKind(request.kind)
        sources = self._source_map(settings)
        queries = [pid_for(kind, raw) for raw in request.ids]
        run_id = self._start_run(
            request.kind,
            "resolve",
            ", ".join(request.ids),
            request.model_dump_json(),
        )
        max_age = (
            None
            if request.refresh or settings.max_age_hours <= 0
            else timedelta(hours=settings.max_age_hours)
        )
        job = self.jobs.create(label=f"resolve {', '.join(request.ids)}")
        self._active_jobs[run_id] = job.id
        self._submit_resolve(
            job,
            run_id,
            kind,
            request.ids,
            queries,
            sources,
            settings,
            max_age,
            refresh=request.refresh or settings.max_age_hours <= 0,
        )
        return JobStarted(job_id=job.id, canon_run_id=run_id)

    async def start_resolve_async(
        self, request: CanonRequest, settings: CanonSettings
    ) -> JobStarted:
        """Create the canon run row on a worker thread and submit the resolve job."""
        if self.jobs.active_count() >= MAX_INFLIGHT_CANON_JOBS:
            raise TooManyJobsError(
                f"at most {MAX_INFLIGHT_CANON_JOBS} canon jobs may run at once"
            )
        kind = EntityKind(request.kind)
        sources = self._source_map(settings)
        queries = [pid_for(kind, raw) for raw in request.ids]
        max_age = (
            None
            if request.refresh or settings.max_age_hours <= 0
            else timedelta(hours=settings.max_age_hours)
        )
        job = self.jobs.create(label=f"resolve {', '.join(request.ids)}")
        try:
            run_id = await asyncio.to_thread(
                self._start_run,
                request.kind,
                "resolve",
                ", ".join(request.ids),
                request.model_dump_json(),
            )
        except BaseException:
            self.jobs.jobs.pop(job.id, None)
            raise
        self._active_jobs[run_id] = job.id
        self._submit_resolve(
            job,
            run_id,
            kind,
            request.ids,
            queries,
            sources,
            settings,
            max_age,
            refresh=request.refresh or settings.max_age_hours <= 0,
        )
        return JobStarted(job_id=job.id, canon_run_id=run_id)

    def _submit_resolve(
        self,
        job: Job,
        run_id: int,
        kind: EntityKind,
        ids: list[str],
        queries: list[Pid],
        sources: dict[EntityKind, list[str]],
        settings: CanonSettings,
        max_age: timedelta | None,
        *,
        refresh: bool = False,
    ) -> None:
        requested = [str(pid) for pid in queries]
        wanted = set(requested)
        answered: set[str] = set()
        http_cache_hits: set[str] = set()

        def on_cache_hit(module: str, _url: str) -> None:
            http_cache_hits.add(module)

        def on_ask(ask: Ask) -> None:
            effective = (
                ask.model_copy(update={"cached": True})
                if not ask.cached
                and not ask.response_ids
                and ask.source in http_cache_hits
                else ask
            )
            job.emit("ask", _ask_view(effective).model_dump(mode="json"))
            answered.update(str(pid) for pid in ask.pids if str(pid) in wanted)
            job.emit(
                "progress",
                {"done": len(answered), "total": len(wanted), "phase": "asking"},
            )

        async def work() -> dict[str, Any]:
            job.emit("progress", {"done": 0, "total": len(wanted), "phase": "asking"})
            async with (
                AsyncExitStack() as stack,
                observe_cache_hits(on_cache_hit),
            ):
                if refresh:
                    stack.enter_context(bypass_http_cache())
                clients = await self._pooled_clients(stack, (kind,), sources)
                canon = Canon(
                    store=self.store,
                    max_age=max_age,
                    rounds=settings.rounds,
                    timeout=settings.timeout,
                    sources=sources or None,
                    on_ask=on_ask,
                    clients=clients,
                )
                try:
                    resolutions = await canon.resolve(kind, ids)
                    job.emit(
                        "progress",
                        {
                            "done": len(wanted),
                            "total": len(wanted),
                            "phase": "storing",
                        },
                    )
                    cached_sources = sorted(http_cache_hits)

                    def _serialize_and_store() -> None:
                        serialized: list[dict[str, Any]] = []
                        for item in resolutions:
                            dumped = item.model_dump(mode="json")
                            if cached_sources:
                                dumped["http_cached_sources"] = cached_sources
                            serialized.append(dumped)
                        self._store_result(run_id, serialized)

                    await asyncio.to_thread(_serialize_and_store)
                except asyncio.CancelledError:
                    await asyncio.to_thread(
                        self._store_result, run_id, [], error="cancelled"
                    )
                    raise
                except Exception as error:
                    await asyncio.to_thread(
                        self._store_result,
                        run_id,
                        [],
                        error=str(error) or type(error).__name__,
                    )
                    raise
                finally:
                    self._active_jobs.pop(run_id, None)
            return {"canon_run_id": run_id}

        self.jobs.submit(job, work())

    def start_harvest(
        self, request: HarvestRequest, settings: CanonSettings
    ) -> JobStarted:
        """Create the canon run row and submit the harvest job."""
        if self.jobs.active_count() >= MAX_INFLIGHT_CANON_JOBS:
            raise TooManyJobsError(
                f"at most {MAX_INFLIGHT_CANON_JOBS} canon jobs may run at once"
            )
        sources = self._source_map(settings)
        run_id = self._start_run(
            "harvest", "harvest", request.endpoint, request.model_dump_json()
        )
        job = self.jobs.create(label=f"harvest {request.endpoint}")
        self._active_jobs[run_id] = job.id
        self._submit_harvest(job, run_id, request, sources, settings)
        return JobStarted(job_id=job.id, canon_run_id=run_id)

    async def start_harvest_async(
        self, request: HarvestRequest, settings: CanonSettings
    ) -> JobStarted:
        """Create the canon run row on a worker thread and submit the harvest job."""
        if self.jobs.active_count() >= MAX_INFLIGHT_CANON_JOBS:
            raise TooManyJobsError(
                f"at most {MAX_INFLIGHT_CANON_JOBS} canon jobs may run at once"
            )
        sources = self._source_map(settings)
        job = self.jobs.create(label=f"harvest {request.endpoint}")
        try:
            run_id = await asyncio.to_thread(
                self._start_run,
                "harvest",
                "harvest",
                request.endpoint,
                request.model_dump_json(),
            )
        except BaseException:
            self.jobs.jobs.pop(job.id, None)
            raise
        self._active_jobs[run_id] = job.id
        self._submit_harvest(job, run_id, request, sources, settings)
        return JobStarted(job_id=job.id, canon_run_id=run_id)

    def _submit_harvest(
        self,
        job: Job,
        run_id: int,
        request: HarvestRequest,
        sources: dict[EntityKind, list[str]],
        settings: CanonSettings,
    ) -> None:
        skip_http_cache = request.refresh or settings.max_age_hours <= 0
        max_age = None if skip_http_cache else timedelta(hours=settings.max_age_hours)

        async def work() -> dict[str, Any]:
            job.emit("progress", {"done": 0, "total": 1, "phase": "harvesting"})
            harvest_asks: list[dict[str, Any]] = []
            http_cache_hits: set[str] = set()

            def on_cache_hit(module: str, _url: str) -> None:
                http_cache_hits.add(module)

            def on_ask(ask: Ask) -> None:
                effective = (
                    ask.model_copy(update={"cached": True})
                    if not ask.cached
                    and not ask.response_ids
                    and ask.source in http_cache_hits
                    else ask
                )
                harvest_asks.append(effective.model_dump(mode="json"))
                job.emit("ask", _ask_view(effective).model_dump(mode="json"))
                job.emit("progress", {"done": 0, "total": 1, "phase": "enriching"})

            # OAI harvests hold work records plus the repository's venue.
            enrich_kinds = (EntityKind.WORK, EntityKind.VENUE) if request.enrich else ()
            async with (
                AsyncExitStack() as stack,
                observe_cache_hits(on_cache_hit),
            ):
                if skip_http_cache:
                    stack.enter_context(bypass_http_cache())
                clients = await self._pooled_clients(stack, enrich_kinds, sources)
                oai_http = await stack.enter_async_context(
                    SafeOaiHttpClient(timeout=settings.timeout)
                )

                def _oai_client() -> BaseApiClient:
                    return BaseApiClient(
                        base_url=request.endpoint,
                        settings=OaiSettings(
                            follow_redirects=False,
                            max_requests_per_second=REQUESTS_PER_SECOND,
                        ),
                        http_client=oai_http,
                    )

                clients["oai"] = _oai_client
                canon = Canon(
                    store=self.store,
                    rounds=settings.rounds,
                    timeout=settings.timeout,
                    sources=sources or None,
                    on_ask=on_ask,
                    max_age=max_age,
                    clients=clients,
                )
                try:
                    entities = await canon.harvest(
                        request.endpoint,
                        metadata_prefix=request.metadata_prefix,
                        set_spec=request.set_spec,
                        from_date=request.from_date,
                        until=request.until,
                        limit=request.limit,
                        enrich=request.enrich,
                    )
                    job.emit("progress", {"done": 1, "total": 1, "phase": "storing"})
                    cached_sources = sorted(http_cache_hits)
                    asks_snapshot = list(harvest_asks)

                    def _serialize_and_store() -> None:
                        resolutions = [
                            {
                                "query": None,
                                "entity": entity.model_dump(mode="json"),
                                "sources_answered": list(entity.records),
                                "failures": [],
                                "asks": list(asks_snapshot),
                                **(
                                    {"http_cached_sources": cached_sources}
                                    if cached_sources
                                    else {}
                                ),
                            }
                            for entity in entities
                        ]
                        self._store_result(run_id, resolutions)

                    await asyncio.to_thread(_serialize_and_store)
                except asyncio.CancelledError:
                    await asyncio.to_thread(
                        self._store_result, run_id, [], error="cancelled"
                    )
                    raise
                except Exception as error:
                    await asyncio.to_thread(
                        self._store_result,
                        run_id,
                        [],
                        error=str(error) or type(error).__name__,
                    )
                    raise
                finally:
                    self._active_jobs.pop(run_id, None)
            return {"canon_run_id": run_id}

        self.jobs.submit(job, work())

    # -- runs ----------------------------------------------------------------

    def list_runs(self, limit: int, offset: int) -> list[CanonRunSummary]:
        """The canon runs, newest first; one query, no result blobs."""
        with self._db_lock:
            rows = self.db.execute(
                "SELECT id, kind, mode, label, status, started_at, finished_at,"
                " entity_count, conflict_count FROM canon_runs"
                " ORDER BY id DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [
            CanonRunSummary(
                id=row[0],
                kind=row[1],
                mode=row[2],
                label=row[3],
                status=row[4],
                started_at=datetime.fromisoformat(row[5]),
                finished_at=datetime.fromisoformat(row[6]) if row[6] else None,
                entity_count=row[7],
                conflict_count=row[8],
            )
            for row in rows
        ]

    def run_detail(
        self,
        run_id: int,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> CanonRunDetail:
        """One run with its entity list, per-field agreement, and coverage.

        When ``limit`` is provided or ``offset`` is nonzero, ``entities`` is
        sliced while ``agreement``, ``coverage``, ``sources``, and
        ``entity_count`` stay full-run.
        """
        row = self._run_row(run_id)
        resolutions = self._resolutions(row)
        entity_rows: list[EntityRow] = []
        entities: list[Canonical] = []
        answered: list[str] = []
        for index, resolution in enumerate(resolutions):
            query = resolution.get("query")
            query_str = None if query is None else f"{query['scheme']}:{query['value']}"
            failures = resolution.get("failures", [])
            if resolution["entity"] is None:
                entity_rows.append(
                    EntityRow(
                        index=index,
                        kind=row["kind"],
                        canonical_id=None,
                        label="",
                        query=query_str,
                        sources=[],
                        conflicts=0,
                        minor=0,
                        failures=len(failures),
                    )
                )
                continue
            entity = _validate_entity(resolution["entity"])
            entities.append(entity)
            pinned, _ = self._pinned(entity)
            answered += resolution.get("sources_answered", [])
            entity_rows.append(
                EntityRow(
                    index=index,
                    kind=str(entity.KIND),
                    canonical_id=entity.canonical_id,
                    label=_entity_label(pinned),
                    query=query_str,
                    sources=_source_order(entity.KIND, entity.records),
                    conflicts=sum(
                        1
                        for entry in entity.provenance.values()
                        if entry.conflict is ConflictLevel.CONFLICT
                    ),
                    minor=sum(
                        1
                        for entry in entity.provenance.values()
                        if entry.conflict is ConflictLevel.MINOR
                    ),
                    failures=len(failures),
                )
            )
        kinds = {str(entity.KIND) for entity in entities}
        if row["kind"] != "harvest" and kinds:
            display = _source_order(EntityKind(row["kind"]), answered)
        else:
            display = sorted(set(answered))
        if limit is not None:
            sliced = entity_rows[offset : offset + limit]
        elif offset > 0:
            sliced = entity_rows[offset:]
        else:
            sliced = entity_rows
        return CanonRunDetail(
            **self._summary(row).model_dump(),
            entities=sliced,
            agreement=_agreement(entities),
            coverage=_coverage(entities),
            sources=display,
            error=row["error"],
            active_job_id=self._active_jobs.get(run_id),
            offset=offset,
            limit=limit,
        )

    def delete_run(self, run_id: int) -> None:
        """Delete one canon run; ``KeyError`` when the id is unknown."""
        with self._db_lock:
            self._run_row(run_id)
            self.db.execute("DELETE FROM canon_runs WHERE id = ?", (run_id,))
            self.db.commit()

    # -- entity view ---------------------------------------------------------

    def entity_view(self, run_id: int, index: int) -> EntityView:
        """One stored entity of a run, fully explained."""
        row = self._run_row(run_id)
        resolutions = self._resolutions(row)
        if index < 0 or index >= len(resolutions):
            raise KeyError(f"run {run_id} has no entity {index}")
        resolution = resolutions[index]
        if resolution["entity"] is None:
            raise KeyError(f"run {run_id} entity {index} was not resolved")
        entity, pin_ids = self._pinned(_validate_entity(resolution["entity"]))
        kind = entity.KIND
        rules = {info.field: info for info in explain_all(kind, FusionPolicy())}
        keys = [
            (source, kind, record_id)
            for source, record_ids in entity.records.items()
            for record_id in record_ids
        ]
        loaded = {record.key: record for record in self.store.records_by_keys(keys)}
        ordered = [
            loaded[f"{source}:{record_id}"]
            for source, record_ids in entity.records.items()
            for record_id in record_ids
            if f"{source}:{record_id}" in loaded
        ]
        asks = [_ask_view_from_json(ask) for ask in resolution.get("asks", [])]
        http_cached = frozenset(resolution.get("http_cached_sources", ()))
        query = resolution.get("query")
        dumped = entity.model_dump(mode="json")
        return EntityView(
            index=index,
            kind=str(kind),
            canonical_id=entity.canonical_id,
            label=_entity_label(entity),
            query=None if query is None else f"{query['scheme']}:{query['value']}",
            identifiers=[
                {
                    "scheme": pid.scheme,
                    "value": pid.value,
                    "url": _pid_url(pid.scheme, pid.value) or "",
                }
                for pid in entity.identifiers
            ],
            sources=self._source_views(entity, ordered, asks, http_cached),
            fields=[
                _field_view(kind, name, entity, dumped, info, pin_ids)
                for name, info in rules.items()
            ],
            links=dumped["links"],
            joins=[
                JoinEdgeView(left=edge.left, right=edge.right, pid=str(edge.pid))
                for edge in join_evidence(ordered)
            ],
            identity_conflicts=[
                conflict.model_dump(mode="json")
                for conflict in entity.identity_conflicts
            ],
            possible_duplicates=[
                duplicate.model_dump(mode="json")
                for duplicate in entity.possible_duplicates
            ],
            metrics=dumped.get("metrics", {}),
            asks=asks,
            # A stored run keeps the failure JSON as written; the model
            # adds the class of a failure stored before classes existed.
            failures=[
                SourceFailure.model_validate(failure).model_dump(mode="json")
                for failure in resolution.get("failures", [])
            ],
            warnings=_warning_views(entity),
            entity=dumped,
        )

    def _pinned(self, entity: Canonical) -> tuple[AnyEntity, dict[str, int]]:
        """Apply the stored pins of one entity at read time.

        The stored run result stays untouched; the returned entity carries
        the pinned values, and the map gives each pinned field its pin id.
        """
        pins = self.store.pins(kind=entity.KIND, canonical_id=entity.canonical_id)
        if not pins:
            return cast(AnyEntity, entity), {}
        return apply_pins(cast(AnyEntity, entity), pins), {
            pin.field: _stored_id(pin) for pin in pins
        }

    def _source_views(
        self,
        entity: Canonical,
        records: list[SourceRecord],
        asks: list[AskView],
        http_cached_sources: Collection[str] = (),
    ) -> list[SourceView]:
        by_source: dict[str, list[AskView]] = {}
        for ask in asks:
            by_source.setdefault(ask.source, []).append(ask)
        http_cached_set = set(http_cached_sources)
        views: list[SourceView] = []
        for source in _source_order(entity.KIND, entity.records):
            source_records = [item for item in records if item.source == source]
            fetched = max((item.fetched_at for item in source_records), default=None)
            response_id = next(
                (
                    item.response_id
                    for item in source_records
                    if item.response_id is not None
                ),
                None,
            )
            response_url: str | None = None
            if response_id is not None:
                try:
                    response_url = redact_url(self.store.response_meta(response_id).url)
                except ValueError:
                    response_url = None
            source_asks = by_source.get(source, [])
            store_cached = bool(source_asks) and all(ask.cached for ask in source_asks)
            http_cached = source in http_cached_set and not any(
                ask.response_ids for ask in source_asks
            )
            views.append(
                SourceView(
                    source=source,
                    title=_SOURCE_TITLES.get(source, source),
                    record_ids=list(entity.records.get(source, [])),
                    fetched_at=fetched,
                    response_id=response_id,
                    response_url=response_url,
                    cached=store_cached or http_cached,
                    record_url=_record_url(source, source_records, entity),
                    docs_url=_docs_urls().get(source),
                )
            )
        return views

    # -- records -------------------------------------------------------------

    def list_records(
        self,
        *,
        source: str | None = None,
        kind: EntityKind | None = None,
        q: str | None = None,
        pid: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> CanonRecordList:
        """Filter and paginate stored canon source records."""
        conditions: list[str] = []
        params: list[Any] = []
        if source is not None:
            conditions.append("r.source = ?")
            params.append(source)
        if kind is not None:
            conditions.append("r.entity = ?")
            params.append(str(kind))
        if q is not None and q.strip():
            needle = f"%{q.strip()}%"
            conditions.append("(r.record_id LIKE ? OR r.facts LIKE ?)")
            params.extend((needle, needle))
        if pid is not None and pid.strip():
            cleaned = pid.strip()
            if ":" in cleaned:
                scheme, _, value = cleaned.partition(":")
                conditions.append(
                    "EXISTS (SELECT 1 FROM links l"
                    " WHERE l.source = r.source AND l.entity = r.entity"
                    " AND l.record_id = r.record_id"
                    " AND l.scheme = ? AND l.value = ?)"
                )
                params.extend((scheme.lower(), value))
            else:
                conditions.append(
                    "EXISTS (SELECT 1 FROM links l"
                    " WHERE l.source = r.source AND l.entity = r.entity"
                    " AND l.record_id = r.record_id AND l.value = ?)"
                )
                params.append(cleaned)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        with self._db_lock:
            total_row = self.db.execute(
                f"SELECT COUNT(*) FROM records r{where}", params
            ).fetchone()
            total = int(total_row[0]) if total_row is not None else 0
            rows = self.db.execute(
                "SELECT r.source, r.entity, r.record_id, r.fetched_at,"
                f" r.response_id, r.facts FROM records r{where}"
                " ORDER BY r.fetched_at DESC, r.source, r.record_id"
                " LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
        items: list[CanonRecordSummary] = []
        for row in rows:
            label = ""
            try:
                facts = json.loads(row[5]) if row[5] else {}
            except (TypeError, ValueError):
                facts = {}
            if isinstance(facts, dict):
                for key in ("title", "name"):
                    candidate = facts.get(key)
                    if isinstance(candidate, str) and candidate:
                        label = candidate
                        break
            items.append(
                CanonRecordSummary(
                    source=row[0],
                    kind=row[1],
                    record_id=row[2],
                    fetched_at=datetime.fromisoformat(row[3]),
                    response_id=row[4],
                    label=label,
                )
            )
        return CanonRecordList(items=items, total=total, offset=offset, limit=limit)

    def aggregates(self) -> CanonAggregates:
        """Compute per-source counts directly over ``canon.sqlite`` via DuckDB."""
        with self._db_lock:
            conn = duckdb.connect(":memory:")
            try:
                conn.execute(
                    f"ATTACH '{_sql_escape(self._db_path)}' AS canon"
                    " (TYPE sqlite, READ_ONLY)"
                )
                record_rows = conn.execute(
                    "SELECT source, COUNT(*) FROM canon.records GROUP BY source"
                ).fetchall()
                ask_rows = conn.execute(
                    "SELECT source, COUNT(*) FROM canon.asks GROUP BY source"
                ).fetchall()
                pin_total_row = conn.execute(
                    "SELECT COUNT(*) FROM canon.pins"
                ).fetchone()
                pin_rows = conn.execute(
                    "SELECT source, COUNT(*) FROM canon.pins"
                    " WHERE source IS NOT NULL GROUP BY source"
                ).fetchall()
                dismissal_rows = conn.execute(
                    "SELECT sources FROM canon.dismissals"
                ).fetchall()
            finally:
                conn.close()
        counts: dict[str, list[int]] = {}

        def bump(src: str, idx: int, amount: int) -> None:
            entry = counts.setdefault(src, [0, 0, 0, 0])
            entry[idx] += amount

        total_records = 0
        for src, n in record_rows:
            bump(str(src), 0, int(n))
            total_records += int(n)
        total_asks = 0
        for src, n in ask_rows:
            bump(str(src), 1, int(n))
            total_asks += int(n)
        total_dismissals = len(dismissal_rows)
        for (raw_sources,) in dismissal_rows:
            if not raw_sources:
                continue
            try:
                parsed = json.loads(raw_sources)
            except (TypeError, ValueError):
                parsed = []
            if isinstance(parsed, list):
                for src in parsed:
                    if isinstance(src, str) and src:
                        bump(src, 2, 1)
        total_pins = int(pin_total_row[0]) if pin_total_row is not None else 0
        for src, n in pin_rows:
            bump(str(src), 3, int(n))
        sources = [
            SourceAggregate(
                source=src,
                records=values[0],
                asks=values[1],
                dismissals=values[2],
                pins=values[3],
            )
            for src, values in sorted(counts.items())
        ]
        return CanonAggregates(
            sources=sources,
            total_records=total_records,
            total_asks=total_asks,
            total_dismissals=total_dismissals,
            total_pins=total_pins,
        )

    def record_view(self, source: str, kind: str, record_id: str) -> SourceRecordView:
        """One stored source record with its facts and its raw payload."""
        entity_kind = EntityKind(kind)
        found = self.store.records_by_keys([(source, entity_kind, record_id)])
        if not found:
            raise KeyError(f"no stored record {source}:{kind}:{record_id}")
        record = found[0]
        response: HttpExchange | None = None
        payload: Any = None
        if record.response_id is not None:
            try:
                meta = self.store.response_meta(record.response_id)
            except ValueError:
                logger.warning("record %s names a missing response", record.key)
            else:
                response = _http_exchange(meta)
                body = self.store.response_body(record.response_id)
                if body:
                    try:
                        payload = json.loads(body)
                    except json.JSONDecodeError:
                        payload = body.decode(errors="replace")
        return SourceRecordView(
            source=source,
            kind=kind,
            record_id=record.record_id,
            fetched_at=record.fetched_at,
            facts=record.facts.model_dump(mode="json"),
            links=[link.model_dump(mode="json") for link in record.links],
            response=response,
            payload=payload,
        )

    # -- rules, sources, discrepancies -----------------------------------------

    def rules(self, kind: EntityKind) -> list[RuleView]:
        """How every fused field of ``kind`` chooses its value."""
        return [_rule_view(info) for info in explain_all(kind, FusionPolicy())]

    def sources_overview(self) -> dict[str, KindSources]:
        """Default and available sources per kind."""
        out: dict[str, KindSources] = {}
        for kind in EntityKind:
            known = SOURCES[kind]
            defaults = [
                name
                for name in DEFAULT_ORDER[kind]
                if name in known and known[name].default
            ]
            out[str(kind)] = KindSources(defaults=defaults, available=list(known))
        return out

    def run_discrepancies(
        self, run_id: int, *, include_minor: bool, include_dismissed: bool = False
    ) -> DiscrepancyList:
        """The disagreements of a run's entities, with index and label.

        Dismissed items are hidden unless ``include_dismissed``; the response
        counts them either way.
        """
        row = self._run_row(run_id)
        resolutions = self._resolutions(row)
        entities = [
            _validate_entity(resolution["entity"])
            for resolution in resolutions
            if resolution["entity"] is not None
        ]
        items = find_discrepancies(entities, include_minor=include_minor)
        rows = _discrepancy_rows(resolutions, entities, items, self.store.dismissals())
        dismissed = sum(1 for item in rows if item.dismissed_by is not None)
        if not include_dismissed:
            rows = [item for item in rows if item.dismissed_by is None]
        return DiscrepancyList(items=rows, dismissed_count=dismissed)

    def discrepancy_exports(
        self, run_id: int, *, include_minor: bool, include_dismissed: bool = False
    ) -> list[Discrepancy]:
        """The raw bibliocanon discrepancies, for the CSV and Markdown exports."""
        row = self._run_row(run_id)
        entities = [
            _validate_entity(resolution["entity"])
            for resolution in self._resolutions(row)
            if resolution["entity"] is not None
        ]
        items = list(find_discrepancies(entities, include_minor=include_minor))
        if include_dismissed:
            return items
        dismissals = self.store.dismissals()
        return [item for item in items if dismissed_by(item, dismissals) is None]

    # -- curation: dismissals, pins, policy, what-if, exports ------------------

    def dismissals(self, kind: EntityKind | None = None) -> list[DismissalView]:
        """The stored dismissals of disagreement classes, newest last."""
        return [_dismissal_view(item) for item in self.store.dismissals(kind)]

    def add_dismissal(self, body: DismissalCreate) -> DismissalView:
        """Store one dismissal of a disagreement class."""
        dismissal = Dismissal(
            kind=EntityKind(body.kind),
            field=body.field,
            sources=tuple(sorted(body.sources)),
            level=ConflictLevel(body.level),
            reason=body.reason,
            note=body.note,
        )
        return _dismissal_view(self.store.add_dismissal(dismissal))

    def remove_dismissal(self, dismissal_id: int) -> bool:
        """Remove one dismissal; ``False`` when the id is unknown."""
        return self.store.remove_dismissal(dismissal_id)

    def pins(
        self,
        *,
        kind: EntityKind | None = None,
        canonical_id: str | None = None,
    ) -> list[PinView]:
        """The stored pins, optionally filtered by kind and canonical id."""
        return [
            _pin_view(item)
            for item in self.store.pins(kind=kind, canonical_id=canonical_id)
        ]

    def add_pin(self, body: PinCreate) -> PinView:
        """Store one pin; a pin for the same entity and field is replaced."""
        kind = EntityKind(body.kind)
        if body.field not in KINDS[kind].canonical.model_fields:
            raise ValueError(f"{kind} has no field {body.field!r}")
        if body.source is None:
            self._check_pin_value(kind, body.field, body.value)
        pin = Pin(
            kind=kind,
            canonical_id=body.canonical_id,
            field=body.field,
            source=body.source,
            value=body.value,
            note=body.note,
        )
        return _pin_view(self.store.add_pin(pin))

    def _check_pin_value(self, kind: EntityKind, field: str, value: Any) -> None:
        """Reject an explicit pin value that the canonical field cannot hold."""
        annotation = KINDS[kind].canonical.model_fields[field].annotation
        if annotation is None:
            return
        try:
            _type_adapter(annotation).validate_python(value)
        except ValueError as error:
            raise ValueError(
                f"{kind}.{field} rejects the pinned value: {error}"
            ) from error

    def remove_pin(self, pin_id: int) -> bool:
        """Remove one pin; ``False`` when the id is unknown."""
        return self.store.remove_pin(pin_id)

    def policy(self, kind: EntityKind) -> PolicyView:
        """The default fusion policy of one kind, with every source and its license."""
        return PolicyView(
            kind=str(kind),
            order=list(DEFAULT_ORDER[kind]),
            sources=[
                PolicySource(
                    name=source,
                    title=display_name(source),
                    license=SOURCE_LICENSES.get(source),
                )
                for source in _source_order(kind, SOURCES[kind])
            ],
            comparison_only=[],
            allowed_licenses=[],
        )

    def what_if(self, run_id: int, policy: WhatIfPolicy) -> WhatIfResponse:
        """Fuse the run's stored records again under a candidate policy.

        The comparison covers the run's resolved entities and their kind;
        nothing is written back.
        """
        row = self._run_row(run_id)
        kind = None if row["kind"] == "harvest" else EntityKind(row["kind"])
        ids = [
            resolution["entity"]["canonical_id"]
            for resolution in self._resolutions(row)
            if resolution["entity"] is not None
        ]
        changes = self.store.what_if(
            FusionPolicy.from_json(policy.model_dump()), kind, ids
        )
        return WhatIfResponse(
            changes=[
                FusionChangeView(
                    canonical_id=change.canonical_id,
                    field=change.field,
                    before=change.before,
                    after=change.after,
                    before_sources=change.before_sources,
                    after_sources=change.after_sources,
                )
                for change in changes
            ],
            entity_count=len(ids),
            changed_entities=len({change.canonical_id for change in changes}),
        )

    def run_export(self, run_id: int, fmt: str) -> tuple[str, str, str]:
        """Render a whole run as a download: body, media type, and file name.

        BibTeX and CSL-JSON hold work runs only.
        """
        row = self._run_row(run_id)
        if row["kind"] != "work" and fmt in {"bibtex", "csl"}:
            raise ValueError("bibtex and csl exports hold work runs only")
        entities = [
            self._pinned(_validate_entity(resolution["entity"]))[0]
            for resolution in self._resolutions(row)
            if resolution["entity"] is not None
        ]
        body, media_type, extension = _export(fmt, entities)
        return body, media_type, f"run-{run_id}.{extension}"

    def entity_export(self, run_id: int, index: int, fmt: str) -> tuple[str, str, str]:
        """Render one entity of a run as a download: body, media type, and file name."""
        row = self._run_row(run_id)
        resolutions = self._resolutions(row)
        if index < 0 or index >= len(resolutions):
            raise KeyError(f"run {run_id} has no entity {index}")
        resolution = resolutions[index]
        if resolution["entity"] is None:
            raise KeyError(f"run {run_id} entity {index} was not resolved")
        entity = self._pinned(_validate_entity(resolution["entity"]))[0]
        body, media_type, extension = _export(fmt, [entity])
        return body, media_type, f"run-{run_id}-entity-{index}.{extension}"

    # -- cache -----------------------------------------------------------------

    def canon_buckets(self) -> list[CacheBucket]:
        """One cache bucket per canon source with stored data.

        ``runs`` counts the stored asks of the source, ``entities`` its
        records; bytes and dates cover its responses and records.
        """
        sources = self.store.stats().get("sources")
        by_source = sources if isinstance(sources, dict) else {}
        buckets: list[CacheBucket] = []
        for source, counts in sorted(by_source.items()):
            with self._db_lock:
                size = self.db.execute(
                    "SELECT (SELECT COALESCE(SUM(LENGTH(body)), 0) FROM responses"
                    " WHERE source = ?)"
                    " + (SELECT COALESCE(SUM(LENGTH(facts)), 0) FROM records"
                    " WHERE source = ?)",
                    (source, source),
                ).fetchone()
                dates = self.db.execute(
                    "SELECT MIN(fetched_at), MAX(fetched_at) FROM ("
                    " SELECT fetched_at FROM responses WHERE source = ?"
                    " UNION ALL SELECT fetched_at FROM records WHERE source = ?)",
                    (source, source),
                ).fetchone()
            oldest = datetime.fromisoformat(dates[0]) if dates[0] else None
            newest = datetime.fromisoformat(dates[1]) if dates[1] else None
            buckets.append(
                CacheBucket(
                    scope="canon",
                    name=source,
                    entities=counts.get("records", 0),
                    runs=counts.get("asks", 0),
                    http_responses=counts.get("responses", 0),
                    bytes=int(size[0]),
                    oldest=oldest,
                    newest=newest,
                )
            )
        return buckets

    def canon_clear(self, name: str | None, older_than_hours: float | None) -> int:
        """Forget stored canon data; return how many rows were removed."""
        older_than = (
            datetime.now(UTC) - timedelta(hours=older_than_hours)
            if older_than_hours is not None
            else None
        )
        with self._db_lock:
            removed = self.store.forget(source=name, older_than=older_than)
            _compact_sqlite(self.db, "canon")
        return removed

    def buckets(self) -> list[CacheBucket]:
        """The canon buckets of the cache stats (``CanonCacheHooks``)."""
        return self.canon_buckets()

    def clear(self, spec: CacheClear) -> int:
        """Remove the canon rows a cache clear names (``CanonCacheHooks``)."""
        if spec.scope == "client":
            return 0
        return self.canon_clear(spec.name, spec.older_than_hours)


__all__ = [
    "DEFAULT_RUN_MAX_AGE_DAYS",
    "DEFAULT_RUN_MAX_BYTES",
    "DEFAULT_RUN_MAX_ROWS",
    "CanonService",
    "TooManyJobsError",
]
