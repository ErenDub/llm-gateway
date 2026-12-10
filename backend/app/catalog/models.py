"""Frozen Pydantic models describing the model catalog (aliases -> deployments)."""

from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

NAME_PATTERN = r"^[a-z0-9][a-z0-9._-]*$"
FORBIDDEN_MODEL_ID = "kodikrouter/auto"

Name = Annotated[str, StringConstraints(pattern=NAME_PATTERN)]
NonEmptyStr = Annotated[str, StringConstraints(min_length=1)]


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def _parse_price(value: object) -> Decimal:
    if not isinstance(value, str):
        raise ValueError('price must be a quoted string, e.g. "3.00"')
    try:
        price = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"price {value!r} is not a valid decimal number") from exc
    if not price.is_finite():
        raise ValueError("price must be a finite number (NaN and Infinity are not allowed)")
    if price < 0:
        raise ValueError("price must not be negative")
    return price


class Deployment(_FrozenModel):
    name: Name
    provider: NonEmptyStr
    model_id: NonEmptyStr
    input_price_per_1m: Decimal
    output_price_per_1m: Decimal

    @field_validator("input_price_per_1m", "output_price_per_1m", mode="before")
    @classmethod
    def _validate_price(cls, value: object) -> Decimal:
        return _parse_price(value)

    @field_validator("model_id")
    @classmethod
    def _validate_model_id(cls, value: str) -> str:
        if value == FORBIDDEN_MODEL_ID:
            raise ValueError(
                f"{FORBIDDEN_MODEL_ID!r} is not allowed: fallback must be done by the gateway"
            )
        if value.startswith("~"):
            raise ValueError(
                f"{value!r} is a moving alias ('~' prefix); pin a concrete model id instead"
            )
        if value.endswith(":batch"):
            raise ValueError(
                f"{value!r} is a batch-only variant (':batch' suffix); use the regular model id"
            )
        return value


class ModelAliasConfig(_FrozenModel):
    """Alias body as written in the catalog file; the alias name is the mapping key."""

    description: str = ""
    deployments: tuple[Deployment, ...] = Field(min_length=1)


class ModelAlias(ModelAliasConfig):
    name: Name


class CatalogConfig(_FrozenModel):
    models: dict[Name, ModelAliasConfig]

    @model_validator(mode="after")
    def _check_unique_deployment_names(self) -> "CatalogConfig":
        counts = Counter(d.name for alias in self.models.values() for d in alias.deployments)
        duplicates = sorted(name for name, count in counts.items() if count > 1)
        if duplicates:
            raise ValueError(
                "deployment names must be unique across the catalog; duplicates: "
                + ", ".join(duplicates)
            )
        return self
