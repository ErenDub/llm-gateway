"""Load the model catalog from YAML into an immutable, queryable Catalog."""

import time
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any, NoReturn

import yaml
from pydantic import ValidationError

from app.api.errors import model_not_found
from app.catalog.models import CatalogConfig, Deployment, ModelAlias


class CatalogError(Exception):
    """Raised when the catalog file cannot be read, parsed or validated."""


class Catalog:
    """Read-only view over a validated catalog; aliases keep file order."""

    __slots__ = ("_aliases", "_deployments", "loaded_at")

    _aliases: Mapping[str, ModelAlias]
    _deployments: Mapping[str, Deployment]
    loaded_at: int

    def __init__(self, config: CatalogConfig) -> None:
        aliases = {
            name: ModelAlias(name=name, description=cfg.description, deployments=cfg.deployments)
            for name, cfg in config.models.items()
        }
        deployments = {d.name: d for alias in aliases.values() for d in alias.deployments}
        object.__setattr__(self, "_aliases", MappingProxyType(aliases))
        object.__setattr__(self, "_deployments", MappingProxyType(deployments))
        object.__setattr__(self, "loaded_at", int(time.time()))

    def __setattr__(self, name: str, value: object) -> NoReturn:
        raise AttributeError("Catalog is immutable")

    def __delattr__(self, name: str) -> NoReturn:
        raise AttributeError("Catalog is immutable")

    def aliases(self) -> list[str]:
        return list(self._aliases)

    def get(self, alias: str) -> ModelAlias:
        found = self._aliases.get(alias)
        if found is None:
            raise model_not_found(alias)
        return found

    def deployments(self, alias: str) -> tuple[Deployment, ...]:
        return self.get(alias).deployments

    def deployment(self, name: str) -> Deployment | None:
        return self._deployments.get(name)

    def all_deployments(self) -> list[Deployment]:
        return list(self._deployments.values())

    def providers(self) -> set[str]:
        return {d.provider for d in self._deployments.values()}


def _read_yaml(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CatalogError(f"catalog file not found: {path}") from exc
    except OSError as exc:
        raise CatalogError(f"cannot read catalog file {path}: {exc}") from exc
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise CatalogError(f"invalid YAML in catalog file {path}: {exc}") from exc


def load_catalog(path: Path) -> Catalog:
    data = _read_yaml(path)
    try:
        config = CatalogConfig.model_validate(data)
    except ValidationError as exc:
        raise CatalogError(f"invalid catalog file {path}:\n{exc}") from exc
    return Catalog(config)
