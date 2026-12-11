"""Build the catalog of bibliofabric clients by introspection.

The catalog describes every ``bibliofabric.<module>`` client: its settings
fields, its resources, and the methods the dashboard can call, with each
parameter's shape for the run form. Nothing is instantiated and no HTTP
request is made; the catalog builds once, lazily, and is cached for the
process lifetime.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import pkgutil
import re
import threading
from collections.abc import Mapping
from datetime import date, datetime
from enum import Enum, EnumType
from importlib import import_module
from types import UnionType
from typing import (
    Any,
    Literal,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from pydantic import BaseModel, SecretStr

import bibliofabric
from bibliofabric import BaseApiClient, Page, Resource

from .schemas import (
    Catalog,
    ClientSpec,
    MethodSpec,
    ParamSpec,
    ParamType,
    ResourceSpec,
    ResultShape,
    RunExample,
    SettingField,
)

logger = logging.getLogger(__name__)

#: module -> source title, from the Clients table in the root AGENTS.md.
_TITLES: dict[str, str] = {
    "openalex": "OpenAlex",
    "openaire": "OpenAIRE",
    "crossref": "Crossref",
    "ror": "ROR",
    "zenodo": "Zenodo",
    "datacite": "DataCite",
    "opencitations": "OpenCitations",
    "doi": "DOI",
    "semanticscholar": "Semantic Scholar",
    "orcid": "ORCID",
    "europepmc": "Europe PMC",
    "wikidata": "Wikidata",
    "doaj": "DOAJ",
    "issn": "ISSN Portal",
    "arxiv": "arXiv",
    "rxiv": "bioRxiv and medRxiv",
    "clinicaltrials": "ClinicalTrials.gov",
    "inspirehep": "INSPIRE-HEP",
    "hal": "HAL",
    "dblp": "DBLP",
    "gleif": "GLEIF",
    "dryad": "Dryad",
    "figshare": "Figshare",
    "nihreporter": "NIH RePORTER",
    "dataverse": "Dataverse",
    "softwareheritage": "Software Heritage",
    "openpolicyfinder": "Open Policy Finder",
    "osfpreprints": "OSF",
    "ukrigtr": "UKRI Gateway to Research",
    "core": "CORE",
    "raid": "RAiD",
    "nsfawards": "NSF Award Search",
    "mirabel": "Mir@bel",
    "mesh": "MeSH",
    "lobidgnd": "Lobid-GND",
    "identifiersdotorg": "Identifiers.org",
    "hkdir": "HK-dir",
    "signposting": "Signposting",
    "jufo": "JUFO",
    "pubmed": "PubMed",
    "re3data": "re3data",
    "viaf": "VIAF",
    "nasads": "NASA ADS",
    "base": "BASE",
    "openlibrary": "Open Library",
    "openapc": "OpenAPC",
    "jct": "JCT",
}

_STANDARD_METHODS = ("get", "batch_get", "search", "collect", "first", "count")
_DROPPED_PARAMS = frozenset({"on_error", "failures", "on_page", "http_client"})
#: Method names every BaseApiClient carries; never callable from the dashboard,
#: whatever a subclass overrides.
_PLUMBING_METHODS = frozenset(dir(BaseApiClient))
#: Parameters that write to the host filesystem; the dashboard must not offer them.
_FILESYSTEM_PARAMS = frozenset({"dest", "destination"})
_SECRET_HINTS = ("key", "token", "secret", "password")
_DOC_SITE = "https://utsmok.github.io/bibliofabric"

#: How deep ``client.<namespace>.<resource>`` may nest.
_MAX_NAMESPACE_DEPTH = 2

_lock = threading.Lock()
_catalog: list[Catalog] = []


def get_catalog() -> Catalog:
    """Return the catalog, building it on first call."""
    if not _catalog:
        with _lock:
            if not _catalog:
                _catalog.append(_build_catalog())
    return _catalog[0]


@functools.cache
def find_client_class(module_name: str) -> tuple[str, type]:
    """Import ``bibliofabric.<module_name>`` and return (prefix, client class).

    Raises ``LookupError`` when the subpackage exports no client class. A
    client either subclasses :class:`bibliofabric.BaseApiClient` or, like
    ``openapc`` (which rides the Zenodo client), at least offers ``aclose``.
    """
    package = import_module(f"bibliofabric.{module_name}")
    matches: list[tuple[str, type]] = []
    for name, value in vars(package).items():
        if not name.endswith("Client") or not isinstance(value, type):
            continue
        if value is BaseApiClient:
            continue
        if issubclass(value, BaseApiClient) or callable(getattr(value, "aclose", None)):
            matches.append((name.removesuffix("Client"), value))
    if not matches:
        msg = f"bibliofabric.{module_name} exports no client class"
        raise LookupError(msg)
    # Prefer the class defined in this module's async client over re-exports.
    matches.sort(
        key=lambda item: not item[1].__module__.endswith(f"{module_name}._async.client")
    )
    return matches[0]


def _first_paragraph(text: str | None) -> str | None:
    if not text:
        return None
    paragraph = text.strip().split("\n\n", 1)[0]
    cleaned = " ".join(line.strip() for line in paragraph.splitlines())
    return cleaned or None


def _args_docs(doc: str | None) -> dict[str, str]:
    """Map parameter names to their lines from a Google-style ``Args:`` section."""
    if not doc:
        return {}
    docs: dict[str, str] = {}
    in_args = False
    current: str | None = None
    for line in doc.splitlines():
        if re.fullmatch(r"\s*Args:\s*", line):
            in_args = True
            continue
        if in_args:
            if re.fullmatch(r"\s*(Returns|Raises|Yields|Examples?):\s*", line):
                break
            match = re.match(r"\s+(\w+)(?:\s*\([^)]*\))?:\s*(.*)$", line)
            if match:
                current = match.group(1)
                docs[current] = match.group(2).strip()
            elif current is not None and line.strip():
                docs[current] = f"{docs[current]} {line.strip()}".strip()
    return docs


def _is_unsupported(func: Any) -> bool:
    target = (
        func.fget if isinstance(func, (property, functools.cached_property)) else func
    )
    return getattr(target, "__name__", "") == "_unsupported"


def _strip_none(annotation: Any) -> tuple[Any, bool]:
    """Return (inner type, was optional) for ``X | None`` annotations."""
    if annotation in (None, type(None)):
        return None, True
    origin = get_origin(annotation)
    if origin is Union or origin is UnionType:
        args = [item for item in get_args(annotation) if item is not type(None)]
        if len(args) == 1:
            return args[0], True
        return annotation, False
    return annotation, False


def _scalar_kind(inner: Any) -> ParamType | None:
    """ParamType of one plain type, or ``None`` when it is not a scalar."""
    if isinstance(inner, type):
        if issubclass(inner, bool):
            return "boolean"
        if issubclass(inner, int):
            return "integer"
        if issubclass(inner, float):
            return "number"
        if issubclass(inner, str):
            return "string"
        if issubclass(inner, date):
            return "date"
    return None


def _param_type(
    annotation: Any,
) -> tuple[ParamType, list[str], dict[str, Any] | None, list[Any]]:
    """Classify one annotation as (ParamType, enum choices, json schema, original choices).

    ``original_choices`` holds the literal values or enum members behind the
    stringified ``choices``, so the runner can coerce a form string back to
    what the method expects.
    """
    inner, _ = _strip_none(annotation)
    if inner is None:
        return "json", [], None, []
    if isinstance(inner, type) and issubclass(inner, SecretStr):
        return "string", [], None, []
    origin = get_origin(inner)
    if origin is Literal:
        args = list(get_args(inner))
        return "enum", [str(item) for item in args], None, args
    if scalar := _scalar_kind(inner):  # datetime subclasses date, so it maps to "date"
        return scalar, [], None, []
    if origin in (list, frozenset, tuple):
        args = get_args(inner)
        if not args or all(
            isinstance(item, type) and item in (str, int) for item in args
        ):
            return "string_list", [], None, []
    if (
        isinstance(inner, type)
        and inner is not BaseModel
        and issubclass(inner, BaseModel)
    ):
        return "json", [], inner.model_json_schema(), []
    if inner is dict or origin in (dict, Mapping):
        return "json", [], None, []
    if isinstance(inner, EnumType):
        members: type[Enum] = inner
        return "enum", [member.name for member in members], None, list(members)
    if origin in (Union, UnionType):
        # A filters model behind ``Model | Mapping | None``: describe the model.
        for arg in get_args(inner):
            if (
                isinstance(arg, type)
                and arg is not BaseModel
                and issubclass(arg, BaseModel)
            ):
                return "json", [], arg.model_json_schema(), []
    # Anything else (unions such as ``str | int``, mappings typed loosely,
    # custom classes with defaults) the form edits as raw JSON.
    return "json", [], None, []


def _callable_annotation(annotation: Any) -> bool:
    origin = get_origin(annotation)
    return origin is not None and getattr(origin, "__name__", "") == "Callable"


def _representable(annotation: Any) -> bool:
    """Whether a value for this annotation round-trips through the run form."""
    inner, _ = _strip_none(annotation)
    if inner is None:
        return True
    if inner is inspect.Parameter.empty or inner is Any:
        return False
    origin = get_origin(inner)
    if origin is not None:
        return getattr(origin, "__name__", "") != "Callable"
    if isinstance(inner, type):
        return issubclass(
            inner, (str, int, float, bool, date, datetime, Mapping, BaseModel)
        ) or isinstance(inner, EnumType)
    return isinstance(inner, (str, int, float, bool))


def _annotation_kind(annotation: Any) -> ResultShape:
    """Result shape for one return annotation."""
    inner, _ = _strip_none(annotation)
    if inner is None:
        return "scalar"
    if isinstance(inner, TypeVar):
        bound = inner.__bound__
        return (
            "one"
            if isinstance(bound, type) and issubclass(bound, BaseModel)
            else "scalar"
        )
    origin = get_origin(inner)
    if origin is Page:
        return "page"
    if origin in (list, tuple, frozenset):
        return "many"
    if origin in (dict, Mapping):
        return "map"
    if isinstance(inner, type) and issubclass(inner, BaseModel):
        return "one"
    return "scalar"


def _json_safe(default: Any) -> Any:
    try:
        json.dumps(default)
    except (TypeError, ValueError):
        return None
    return default


def _method_spec(name: str, func: Any, doc: str | None) -> MethodSpec | None:
    """Describe one callable, or ``None`` when the dashboard must not offer it."""
    try:
        signature = inspect.signature(func)
        hints = get_type_hints(func)
    except (TypeError, NameError):
        return None
    params: list[ParamSpec] = []
    docs = _args_docs(doc)
    for parameter_name, parameter in signature.parameters.items():
        if parameter_name == "self":
            continue
        if parameter_name in _DROPPED_PARAMS or parameter_name in _FILESYSTEM_PARAMS:
            continue
        annotation = hints.get(parameter_name, inspect.Parameter.empty)
        if _callable_annotation(annotation):
            continue
        if annotation is inspect.Parameter.empty or not _representable(annotation):
            if parameter.default is inspect.Parameter.empty:
                return None
            continue
        if "Path" in repr(annotation):
            # A filesystem path parameter writes to the host; never expose it.
            return None
        kind, choices, json_schema, values = _param_type(annotation)
        _, optional = _strip_none(annotation)
        has_default = parameter.default is not inspect.Parameter.empty
        params.append(
            ParamSpec(
                name=parameter_name,
                type=kind,
                required=not has_default and not optional,
                default=_json_safe(parameter.default) if has_default else None,
                choices=choices,
                doc=docs.get(parameter_name),
                json_schema=json_schema,
            )
        )
        if choices and values:
            params[-1]._original_choices = values
    if name in _PLUMBING_METHODS:
        # Overridden base-client plumbing (request, aclose, download, ...).
        return None
    param_names = {param.name for param in params}
    return MethodSpec(
        name=name,
        doc=_first_paragraph(doc),
        shape=_annotation_kind(hints.get("return", inspect.Parameter.empty)),
        params=params,
        # ``get``/``batch_get`` cache per entity only when they take an id.
        cacheable_per_entity=(name == "get" and "id" in param_names)
        or (name == "batch_get" and "ids" in param_names),
    )


def _collect_async_defs(cls: type, stop_at: tuple[type, ...]) -> list[str]:
    """Public async method names defined on ``cls`` or its subclasses below ``stop_at``.

    Base-client plumbing (``request``, ``aclose``, ...) is excluded wherever
    it is defined, so an override can never re-expose it.
    """
    names: list[str] = []
    for klass in reversed(cls.__mro__):
        if any(klass is base for base in (*stop_at, object)):
            continue
        for name, value in vars(klass).items():
            if name.startswith("_") or name == "iterate":
                continue
            if name in _PLUMBING_METHODS:
                continue
            if inspect.iscoroutinefunction(value):
                names.append(name)
    return names


def _standard_resource_methods(resource_cls: type) -> list[tuple[str, Any]]:
    """The base Resource entry points this resource actually serves."""
    out: list[tuple[str, Any]] = []
    for name in _STANDARD_METHODS:
        func = getattr(resource_cls, name, None)
        if func is None or not callable(func):
            continue
        if _is_unsupported(func):
            continue
        if name == "batch_get" and getattr(resource_cls, "batch_size", 0) == 0:
            continue
        out.append((name, func))
    return out


def _describe_methods(
    standard: list[tuple[str, Any]], extras: list[tuple[str, Any]]
) -> list[MethodSpec]:
    specs: dict[str, MethodSpec] = {}
    for name, func in (*standard, *extras):
        if _is_unsupported(func):
            continue
        spec = _method_spec(name, func, inspect.getdoc(func))
        if spec is not None:
            specs[name] = spec
    standard_names = {name for name, _ in standard}
    ordered = [specs[name] for name, _ in standard if name in specs]
    ordered += [spec for name, spec in specs.items() if name not in standard_names]
    return ordered


def _model_path(resource_cls: type, module_name: str) -> str | None:
    model = getattr(resource_cls, "model", None)
    if not isinstance(model, type) or not issubclass(model, BaseModel):
        return None
    try:
        models_module = import_module(f"bibliofabric.{module_name}.models")
    except ImportError:
        models_module = None
    if models_module is not None and hasattr(models_module, model.__name__):
        return f"bibliofabric.{module_name}.models.{model.__name__}"
    if model.__module__.startswith("bibliofabric."):
        return f"{model.__module__}.{model.__qualname__}"
    return None


def _property_getters(cls: type) -> list[tuple[str, Any]]:
    """The (name, fget) of every non-private property of ``cls``."""
    out: list[tuple[str, Any]] = []
    for klass in cls.__mro__:
        if klass is object:
            continue
        for attr_name, attr in vars(klass).items():
            if attr_name.startswith("_") or not isinstance(
                attr, (property, functools.cached_property)
            ):
                continue
            fget = (
                attr.func if isinstance(attr, functools.cached_property) else attr.fget
            )
            if fget is not None and all(name != attr_name for name, _ in out):
                out.append((attr_name, fget))
    return out


def _describable_class(return_type: Any) -> type | None:
    """The class behind a describable resource property, or ``None``.

    It must be defined inside bibliofabric, and it must be a resource holder,
    not a data model or a raw client.
    """
    if (
        isinstance(return_type, type)
        and return_type.__module__.split(".")[0] == "bibliofabric"
        and not issubclass(return_type, (BaseModel, BaseApiClient))
    ):
        return return_type
    return None


def _describe_resource(
    name: str,
    fget: Any,
    module_name: str,
    *,
    depth: int = 0,
    seen: frozenset[type] = frozenset(),
) -> list[ResourceSpec]:
    """Describe one resource property of a client, standard or composite.

    Namespaces (``ukrigtr.v3``, ``jufo.v2``) hold sub-resources as their own
    properties; those come back as dotted names such as ``v3.awards``.
    """
    try:
        hints = get_type_hints(fget)
    except (TypeError, NameError):
        return []
    return_type = hints.get("return")
    resource_cls = _describable_class(return_type)
    if resource_cls is None or resource_cls in seen:
        return []
    doc = _first_paragraph(inspect.getdoc(fget) or inspect.getdoc(resource_cls))
    standard = _standard_resource_methods(resource_cls)
    extras = [
        (method_name, getattr(resource_cls, method_name))
        for method_name in _collect_async_defs(resource_cls, (Resource, BaseApiClient))
        if method_name not in _STANDARD_METHODS
    ]
    methods = _describe_methods(standard, extras)
    specs: list[ResourceSpec] = []
    if methods:
        model = None
        path = None
        if issubclass(resource_cls, Resource):
            model = _model_path(resource_cls, module_name)
            path = getattr(resource_cls, "path", None)
        specs.append(
            ResourceSpec(
                name=name,
                model=model,
                path=path if isinstance(path, str) else None,
                doc=doc,
                methods=methods,
            )
        )
    if depth >= _MAX_NAMESPACE_DEPTH:
        return specs
    for prop_name, prop_fget in _property_getters(resource_cls):
        specs.extend(
            _describe_resource(
                f"{name}.{prop_name}",
                prop_fget,
                module_name,
                depth=depth + 1,
                seen=seen | {resource_cls},
            )
        )
    return specs


def _settings_fields(settings_cls: type[BaseModel]) -> list[SettingField]:
    fields: list[SettingField] = []
    config = getattr(settings_cls, "model_config", {})
    prefix = str(config.get("env_prefix", "") or "")
    for name, field in settings_cls.model_fields.items():
        annotation = field.annotation
        if annotation is None:
            continue
        kind, choices, _schema, _values = _param_type(annotation)
        inner, _ = _strip_none(annotation)
        is_secret_type = isinstance(inner, type) and (
            inner is SecretStr or inner.__name__ == "SecretStr"
        )
        secret = is_secret_type or (
            not name.endswith("_url")
            and any(hint in name.lower() for hint in _SECRET_HINTS)
        )
        default: Any = None
        if field.default is not None:
            default = _json_safe(field.default)
        elif field.default_factory is not None:
            factory = cast(Any, field.default_factory)
            try:
                default = _json_safe(factory())
            except TypeError:
                default = None
        fields.append(
            SettingField(
                name=name,
                env=f"{prefix}{name}".upper(),
                type=kind,
                secret=secret,
                choices=choices or None,
                doc=field.description,
                default=default,
            )
        )
    return fields


def _base_url(module_name: str) -> str | None:
    """The client's default base URL, read from its dialect/config constants."""
    for sub in ("dialect", "config"):
        try:
            module = import_module(f"bibliofabric.{module_name}.{sub}")
        except ImportError:
            continue
        for name, value in vars(module).items():
            if (
                isinstance(value, str)
                and value.startswith(("http://", "https://"))
                and name.upper().endswith("BASE_URL")
            ):
                return value
    return None


def _describe_client(module_name: str) -> ClientSpec | None:
    try:
        _prefix, client_cls = find_client_class(module_name)
    except (ImportError, LookupError) as error:
        logger.debug("Skipping bibliofabric.%s: %s", module_name, error)
        return None

    settings_fields: list[SettingField] = []
    try:
        init_hints = get_type_hints(client_cls.__init__)
        settings_annotation = init_hints.get("settings")
        inner, _ = _strip_none(settings_annotation)
        if isinstance(inner, type) and issubclass(inner, BaseModel):
            settings_fields = _settings_fields(inner)
    except (TypeError, NameError):
        logger.debug("No settings class found for bibliofabric.%s", module_name)

    resources: list[ResourceSpec] = []
    for resource_name, resource_fget in _property_getters(client_cls):
        for spec in _describe_resource(resource_name, resource_fget, module_name):
            if all(item.name != spec.name for item in resources):
                resources.append(spec)

    client_methods: list[MethodSpec] = []
    for method_name in sorted(_collect_async_defs(client_cls, (BaseApiClient,))):
        func = getattr(client_cls, method_name)
        spec = _method_spec(method_name, func, inspect.getdoc(func))
        if spec is not None:
            client_methods.append(spec)

    client = ClientSpec(
        module=module_name,
        title=_TITLES.get(module_name, module_name),
        client_class=client_cls.__name__,
        doc=_first_paragraph(inspect.getdoc(client_cls)),
        docs_url=f"{_DOC_SITE}/{module_name}/",
        base_url=_base_url(module_name),
        settings=settings_fields,
        resources=resources,
        client_methods=client_methods,
    )
    client.examples = _validated_examples(module_name, client)
    return client


def _validated_examples(module_name: str, client: ClientSpec) -> list[RunExample]:
    """The curated presets of ``module`` whose call still fits the catalog."""
    out: list[RunExample] = []
    for example in _EXAMPLES.get(module_name, []):
        resource = (
            next((r for r in client.resources if r.name == example.resource), None)
            if example.resource is not None
            else None
        )
        if example.resource is not None and resource is None:
            logger.debug("Dropping stale %s example %r", module_name, example.label)
            continue
        methods = resource.methods if resource is not None else client.client_methods
        method = next((m for m in methods if m.name == example.method), None)
        if method is None or set(example.args) - {p.name for p in method.params}:
            logger.debug("Dropping stale %s example %r", module_name, example.label)
            continue
        out.append(example)
    return out


#: Curated example calls per module, shown as one-click presets in Explore.
#: Each entry is validated against the live catalog; stale ones are dropped.
_EXAMPLES: dict[str, list[RunExample]] = {
    "openalex": [
        RunExample(
            label="Work by id",
            resource="works",
            method="get",
            args={"id": "W2741809807"},
        ),
        RunExample(
            label="Search works",
            resource="works",
            method="search",
            args={"query": "printed biofabrication", "page_size": 5},
        ),
    ],
    "crossref": [
        RunExample(
            label="Work by DOI",
            resource="works",
            method="get",
            args={"id": "10.1038/nature12373"},
        ),
        RunExample(
            label="Search works",
            resource="works",
            method="search",
            args={"query": "machine learning", "page_size": 5},
        ),
    ],
    "datacite": [
        RunExample(
            label="DOI lookup",
            resource="dois",
            method="get",
            args={"id": "10.1038/nature12373"},
        ),
    ],
    "ror": [
        RunExample(
            label="Search organizations",
            resource="organizations",
            method="search",
            args={"query": "Utrecht University"},
        ),
    ],
    "orcid": [
        RunExample(
            label="Record by ORCID",
            resource="records",
            method="get",
            args={"id": "0000-0002-1825-0097"},
        ),
    ],
    "semanticscholar": [
        RunExample(
            label="Paper by DOI",
            resource="papers",
            method="get",
            args={"id": "DOI:10.1038/nature12373"},
        ),
    ],
    "europepmc": [
        RunExample(
            label="Search articles",
            resource="articles",
            method="search",
            args={"query": "CRISPR", "page_size": 5},
        ),
    ],
    "pubmed": [
        RunExample(
            label="Search PubMed",
            resource="ids",
            method="search",
            args={"query": "mRNA vaccine"},
        ),
    ],
    "wikidata": [
        RunExample(
            label="Entity by QID",
            resource="entities",
            method="get",
            args={"id": "Q42"},
        ),
        RunExample(
            label="SPARQL query",
            resource="sparql",
            method="query",
            args={
                "query": "SELECT ?item ?itemLabel WHERE { ?item wdt:P31 wd:Q5."
                " SERVICE wikibase:label { bd:serviceParam wikibase:language 'en'. }"
                " } LIMIT 5"
            },
        ),
    ],
    "zenodo": [
        RunExample(
            label="Search records",
            resource="records",
            method="search",
            args={"query": "open access", "page_size": 5},
        ),
        RunExample(
            label="OAI Identify",
            resource="oai",
            method="identify",
            args={},
        ),
    ],
    "arxiv": [
        RunExample(
            label="Search preprints",
            resource="query",
            method="search",
            args={"query": "black holes", "page_size": 5},
        ),
        RunExample(
            label="OAI Identify",
            resource="oai",
            method="identify",
            args={},
        ),
    ],
    "dblp": [
        RunExample(
            label="Search publications",
            resource="publications",
            method="search",
            args={"query": "knowledge graphs", "page_size": 5},
        ),
    ],
    "doaj": [
        RunExample(
            label="Search articles",
            resource="articles",
            method="search",
            args={"query": "open access", "page_size": 5},
        ),
    ],
    "openlibrary": [
        RunExample(
            label="Search works",
            resource="works",
            method="search",
            args={"query": "dune", "page_size": 5},
        ),
    ],
    "clinicaltrials": [
        RunExample(
            label="Search studies",
            resource="studies",
            method="search",
            args={"query": "immunotherapy", "page_size": 5},
        ),
    ],
}


def _build_catalog() -> Catalog:
    clients: list[ClientSpec] = []
    for module_info in sorted(
        (item for item in pkgutil.iter_modules(bibliofabric.__path__) if item.ispkg),
        key=lambda item: item.name,
    ):
        spec = _describe_client(module_info.name)
        if spec is not None:
            clients.append(spec)
    return Catalog(
        clients=clients,
        bibliofabric_version=getattr(bibliofabric, "__version__", "unknown"),
    )
