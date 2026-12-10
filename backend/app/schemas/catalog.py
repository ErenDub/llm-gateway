"""Admin view of the model catalog. Prices are decimal strings, never floats."""

from pydantic import BaseModel

from app.catalog.models import Deployment, ModelAlias


class DeploymentOut(BaseModel):
    name: str
    provider: str
    model_id: str
    input_price_per_1m: str
    output_price_per_1m: str

    @classmethod
    def from_model(cls, deployment: Deployment) -> "DeploymentOut":
        return cls(
            name=deployment.name,
            provider=deployment.provider,
            model_id=deployment.model_id,
            input_price_per_1m=str(deployment.input_price_per_1m),
            output_price_per_1m=str(deployment.output_price_per_1m),
        )


class AliasOut(BaseModel):
    name: str
    description: str
    deployments: list[DeploymentOut]

    @classmethod
    def from_model(cls, alias: ModelAlias) -> "AliasOut":
        return cls(
            name=alias.name,
            description=alias.description,
            deployments=[DeploymentOut.from_model(d) for d in alias.deployments],
        )


class CatalogOut(BaseModel):
    data: list[AliasOut]
