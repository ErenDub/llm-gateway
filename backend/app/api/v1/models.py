"""OpenAI-compatible model listing. Exposes aliases only, never deployments."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_catalog, require_api_key
from app.catalog import Catalog
from app.schemas.openai import ModelList, ModelObject

router = APIRouter(prefix="/v1", tags=["models"], dependencies=[Depends(require_api_key)])

CatalogDep = Annotated[Catalog, Depends(get_catalog)]


def _model_object(alias: str, catalog: Catalog) -> ModelObject:
    return ModelObject(id=alias, created=catalog.loaded_at)


@router.get("/models", response_model=ModelList)
async def list_models(catalog: CatalogDep) -> ModelList:
    """List every model alias in catalog order."""
    return ModelList(data=[_model_object(alias, catalog) for alias in catalog.aliases()])


@router.get("/models/{model:path}", response_model=ModelObject)
async def retrieve_model(model: str, catalog: CatalogDep) -> ModelObject:
    """Return one alias; unknown names raise model_not_found (404)."""
    return _model_object(catalog.get(model).name, catalog)
