"""Load the model catalog from YAML into an immutable, queryable Catalog."""

import time
from collections.abc import Hashable, Mapping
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


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects a repeated mapping key instead of keeping the last value."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        self._check_unique_keys(node)
        return super().construct_mapping(node, deep=deep)

    def _check_unique_keys(self, node: yaml.MappingNode) -> None:
        # Runs before merge keys (<<) are expanded, so overriding a merged key stays legal.
        seen: set[Hashable] = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue
            key = self.construct_object(key_node, deep=True)
            if not isinstance(key, Hashable):
                continue  # SafeLoader reports unhashable keys itself
            if key in seen:
                line = key_node.start_mark.line + 1
                raise yaml.YAMLError(f"duplicate key {key!r} at line {line}")
            seen.add(key)


def _read_yaml(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CatalogError(f"catalog file not found: {path}") from exc
    except OSError as exc:
        raise CatalogError(f"cannot read catalog file {path}: {exc}") from exc
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise CatalogError(f"invalid YAML in catalog file {path}: {exc}") from exc


def load_catalog(path: Path) -> Catalog:
    data = _read_yaml(path)
    try:
        config = CatalogConfig.model_validate(data)
    except ValidationError as exc:
        raise CatalogError(f"invalid catalog file {path}:\n{exc}") from exc
    return Catalog(config)
