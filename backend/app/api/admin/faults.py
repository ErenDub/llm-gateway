"""Admin endpoints for injecting faults into deployments (demos and testing)."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import get_catalog, get_faults, require_admin
from app.api.errors import not_found
from app.catalog import Catalog
from app.routing import FaultInjector
from app.schemas.faults import FaultIn, FaultList, FaultOut

UNKNOWN_DEPLOYMENT_MESSAGE = "Unknown deployment"
FAULT_NOT_FOUND_MESSAGE = "No fault is set for this deployment"

router = APIRouter(
    prefix="/admin/faults", tags=["admin: faults"], dependencies=[Depends(require_admin)]
)

CatalogDep = Annotated[Catalog, Depends(get_catalog)]
FaultsDep = Annotated[FaultInjector, Depends(get_faults)]


@router.get("", response_model=FaultList)
async def list_faults(faults: FaultsDep) -> FaultList:
    """List active faults with their remaining uses."""
    return FaultList(data=[FaultOut.from_fault(name, f) for name, f in faults.list().items()])


@router.put("/{deployment}", response_model=FaultOut)
async def set_fault(
    deployment: str, body: FaultIn, catalog: CatalogDep, faults: FaultsDep
) -> FaultOut:
    """Activate a fault for a deployment, replacing any existing one."""
    if catalog.deployment(deployment) is None:
        raise not_found(UNKNOWN_DEPLOYMENT_MESSAGE)
    fault = body.to_fault()
    faults.set(deployment, fault)
    return FaultOut.from_fault(deployment, fault)


@router.delete("/{deployment}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_fault(deployment: str, faults: FaultsDep) -> None:
    """Remove a deployment's fault."""
    if not faults.remove(deployment):
        raise not_found(FAULT_NOT_FOUND_MESSAGE)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_faults(faults: FaultsDep) -> None:
    """Remove all faults."""
    faults.clear()
