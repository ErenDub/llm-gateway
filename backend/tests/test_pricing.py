"""Pure unit tests for Decimal cost calculation (no DB, no HTTP)."""

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from app.billing import calculate_cost, cost_for_deployment
from app.billing.pricing import COST_QUANTUM
from app.catalog import load_catalog
from app.catalog.models import Deployment

FIXTURE_CATALOG = Path(__file__).parent / "fixtures" / "catalog.yaml"
FIXTURE_DEPLOYMENTS = load_catalog(FIXTURE_CATALOG).all_deployments()


def test_zero_tokens_cost_zero() -> None:
    cost = calculate_cost(0, 0, Decimal("4.00"), Decimal("20.00"))

    assert isinstance(cost, Decimal)
    assert cost == Decimal("0")
    assert cost.as_tuple().exponent == -8


@pytest.mark.parametrize(
    ("input_tokens", "output_tokens", "input_price", "output_price", "expected"),
    [
        (1_000, 500, Decimal("0.065"), Decimal("0.26"), Decimal("0.00019500")),
        (1_234, 567, Decimal("4.00"), Decimal("20.00"), Decimal("0.01627600")),
        (1, 0, Decimal("0.065"), Decimal("0"), Decimal("0.00000007")),
        (10_000_000, 10_000_000, Decimal("4.00"), Decimal("20.00"), Decimal("240.00000000")),
    ],
    ids=["small-prices", "mixed-counts", "half-up-rounding", "large-counts"],
)
def test_known_costs(
    input_tokens: int,
    output_tokens: int,
    input_price: Decimal,
    output_price: Decimal,
    expected: Decimal,
) -> None:
    cost = calculate_cost(input_tokens, output_tokens, input_price, output_price)

    assert cost == expected
    assert str(cost) == str(expected)
    assert cost.as_tuple().exponent == -8


def test_no_double_rounding() -> None:
    # Each part alone is 0.000000005, which rounds half-up to 0.00000001; rounding
    # the parts separately would give 0.00000002. The exact sum is 0.00000001.
    price = Decimal("0.005")
    separately_rounded = calculate_cost(1, 0, price, price) + calculate_cost(0, 1, price, price)
    assert separately_rounded == Decimal("0.00000002")

    assert calculate_cost(1, 1, price, price) == Decimal("0.00000001")


@pytest.mark.parametrize("tokens", [-1, -1_000])
def test_negative_tokens_rejected(tokens: int) -> None:
    with pytest.raises(ValueError):
        calculate_cost(tokens, 0, Decimal("1"), Decimal("1"))
    with pytest.raises(ValueError):
        calculate_cost(0, tokens, Decimal("1"), Decimal("1"))


@pytest.mark.parametrize("tokens", [True, 1.5])
def test_non_int_tokens_rejected(tokens: object) -> None:
    with pytest.raises(TypeError):
        calculate_cost(tokens, 0, Decimal("1"), Decimal("1"))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        calculate_cost(0, tokens, Decimal("1"), Decimal("1"))  # type: ignore[arg-type]


def test_float_price_rejected() -> None:
    with pytest.raises(TypeError):
        calculate_cost(1, 1, 0.065, Decimal("1"))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        calculate_cost(1, 1, Decimal("1"), 0.065)  # type: ignore[arg-type]


def test_negative_price_rejected() -> None:
    with pytest.raises(ValueError):
        calculate_cost(1, 1, Decimal("-0.01"), Decimal("1"))
    with pytest.raises(ValueError):
        calculate_cost(1, 1, Decimal("1"), Decimal("-0.01"))


def test_cost_for_deployment_matches_calculate_cost() -> None:
    deployment = Deployment(
        name="test.pricing",
        provider="kodikrouter",
        model_id="vendor-a/model-1",
        input_price_per_1m="4.00",
        output_price_per_1m="20.00",
    )

    cost = cost_for_deployment(deployment, 1_234, 567)

    assert cost == calculate_cost(1_234, 567, Decimal("4.00"), Decimal("20.00"))
    assert cost == Decimal("0.01627600")


@pytest.mark.parametrize("deployment", FIXTURE_DEPLOYMENTS, ids=lambda d: d.name)
def test_fixture_catalog_deployment_cost(deployment: Deployment) -> None:
    expected = (
        (deployment.input_price_per_1m + deployment.output_price_per_1m) / Decimal("1000")
    ).quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)

    assert cost_for_deployment(deployment, 1_000, 1_000) == expected
