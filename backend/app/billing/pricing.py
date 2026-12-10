"""Exact request cost calculation using Decimal arithmetic only.

Formula::

    cost = (input_tokens * input_price_per_1m + output_tokens * output_price_per_1m)
           / 1_000_000

Prices are quoted per one million tokens. The numerator is computed exactly,
then divided by one million (exact, since it is a power of ten), all under a
high-precision local context that traps ``Inexact`` so no intermediate step can
silently round.

Rounding rule: the exact total is quantized exactly ONCE, at the very end, to
8 decimal places (``COST_QUANTUM``, matching the ``NUMERIC(18, 8)`` column)
using ``ROUND_HALF_UP``. Per-component rounding is deliberately avoided so that
input and output costs cannot accumulate separate rounding errors.
"""

from decimal import ROUND_HALF_UP, Context, Decimal, Inexact, localcontext

from app.catalog.models import Deployment

COST_QUANTUM = Decimal("0.00000001")
ONE_MILLION = Decimal(1_000_000)

_EXACT_CONTEXT = Context(prec=100, rounding=ROUND_HALF_UP, traps=[Inexact])


def _check_tokens(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{name} must be >= 0, got {value}")


def _check_price(name: str, value: Decimal) -> None:
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal, got {type(value).__name__}")
    if not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal, got {value}")
    if value < 0:
        raise ValueError(f"{name} must be >= 0, got {value}")


def calculate_cost(
    input_tokens: int,
    output_tokens: int,
    input_price_per_1m: Decimal,
    output_price_per_1m: Decimal,
) -> Decimal:
    """Return the cost of a request, quantized once to 8 places with ROUND_HALF_UP."""
    _check_tokens("input_tokens", input_tokens)
    _check_tokens("output_tokens", output_tokens)
    _check_price("input_price_per_1m", input_price_per_1m)
    _check_price("output_price_per_1m", output_price_per_1m)

    with localcontext(_EXACT_CONTEXT):
        total = input_tokens * input_price_per_1m + output_tokens * output_price_per_1m
        exact = total / ONE_MILLION
    return exact.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)


def cost_for_deployment(deployment: Deployment, input_tokens: int, output_tokens: int) -> Decimal:
    """Return the request cost using ``deployment``'s per-1M token prices."""
    return calculate_cost(
        input_tokens,
        output_tokens,
        deployment.input_price_per_1m,
        deployment.output_price_per_1m,
    )
