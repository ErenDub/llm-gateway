"""Admin view of the model catalog: aliases with deployments in fallback order."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_catalog, require_admin
from app.catalog import Catalog
from app.schemas.catalog import AliasOut, CatalogOut

router = APIRouter(
    prefix="/admin/catalog", tags=["admin: catalog"], dependencies=[Depends(require_admin)]
)

CatalogDep = Annotated[Catalog, Depends(get_catalog)]


@router.get("", response_model=CatalogOut)
async def get_catalog_view(catalog: CatalogDep) -> CatalogOut:
    """Every alias in catalog order; deployments in fallback order; prices as strings."""
    return CatalogOut(data=[AliasOut.from_model(catalog.get(a)) for a in catalog.aliases()])
