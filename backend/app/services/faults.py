"""Parse the faults configured through the FAULTS setting."""

from pydantic import ConfigDict, TypeAdapter, ValidationError

from app.catalog import Catalog
from app.routing import Fault
from app.schemas.faults import FaultIn


class _ConfiguredFault(FaultIn):
    # A misspelled key (e.g. "time") must not silently turn into a permanent fault.
    model_config = ConfigDict(extra="forbid")


_FAULTS_ADAPTER = TypeAdapter(dict[str, _ConfiguredFault])


def parse_faults(raw: str, catalog: Catalog) -> dict[str, Fault]:
    """Parse a JSON object mapping deployment name to fault; blank means no faults.

    Raises ValueError on bad JSON, an invalid fault or a deployment not in the catalog.
    """
    if not raw.strip():
        return {}
    try:
        configured = _FAULTS_ADAPTER.validate_json(raw)
    except ValidationError as exc:
        raise ValueError(f"invalid FAULTS: {exc}") from exc
    unknown = sorted(name for name in configured if catalog.deployment(name) is None)
    if unknown:
        raise ValueError(f"invalid FAULTS: unknown deployments: {', '.join(unknown)}")
    return {name: fault.to_fault() for name, fault in configured.items()}
