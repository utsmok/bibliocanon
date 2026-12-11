"""``/api/catalog`` and ``/api/schema/{model_path}``."""

from __future__ import annotations

import importlib.util
from importlib import import_module

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import registry

router = APIRouter(prefix="/api", tags=["catalog"])

_SCHEMA_PREFIXES = ("bibliofabric.", "bibliocanon.")


@router.get("/catalog")
def get_catalog() -> registry.Catalog:
    """Every client the dashboard can drive (built on first call)."""
    return registry.get_catalog()


@router.get("/schema/{model_path:path}")
def get_schema(model_path: str) -> dict[str, object]:
    """The pydantic JSON schema of one bibliofabric or bibliocanon model."""
    if not model_path.startswith(_SCHEMA_PREFIXES):
        raise HTTPException(
            status_code=422,
            detail="model_path must start with bibliofabric. or bibliocanon.",
        )
    parts = model_path.split(".")
    module: object = None
    imported = ""
    for index in range(len(parts), 0, -1):
        candidate = ".".join(parts[:index])
        if importlib.util.find_spec(candidate) is not None:
            module = import_module(candidate)
            imported = candidate
            break
    if module is None:
        raise HTTPException(
            status_code=404, detail=f"unknown module for {model_path!r}"
        )
    target: object = module
    attribute_path = model_path[len(imported) :].lstrip(".")
    for attribute in attribute_path.split("."):
        if attribute:
            if not hasattr(target, attribute):
                raise HTTPException(
                    status_code=404, detail=f"unknown model {model_path!r}"
                )
            target = getattr(target, attribute)
    if not (isinstance(target, type) and issubclass(target, BaseModel)):
        raise HTTPException(
            status_code=422, detail=f"{model_path!r} is not a pydantic model"
        )
    return target.model_json_schema(mode="serialization")
