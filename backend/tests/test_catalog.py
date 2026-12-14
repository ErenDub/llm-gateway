from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.api.errors import GatewayError
from app.catalog import Catalog, CatalogError, load_catalog

TESTS_DIR = Path(__file__).parent
FIXTURE_CATALOG = TESTS_DIR / "fixtures" / "catalog.yaml"
REAL_CATALOG = TESTS_DIR.parent / "catalog.yaml"


def _deployment(
    name: str = "dep",
    model_id: str = "vendor-a/model-1",
    input_price: object = "1.00",
    output_price: object = "2.00",
) -> dict[str, Any]:
    return {
        "name": name,
        "provider": "kodikrouter",
        "model_id": model_id,
        "input_price_per_1m": input_price,
        "output_price_per_1m": output_price,
    }


def _write_catalog(tmp_path: Path, models: dict[str, Any]) -> Path:
    path = tmp_path / "catalog.yaml"
    path.write_text(yaml.safe_dump({"models": models}), encoding="utf-8")
    return path


def _single(tmp_path: Path, **overrides: Any) -> Path:
    """Catalog with one alias "alias" holding one deployment with the given overrides."""
    return _write_catalog(tmp_path, {"alias": {"deployments": [_deployment(**overrides)]}})


def _load_error(path: Path) -> str:
    with pytest.raises(CatalogError) as exc_info:
        load_catalog(path)
    return str(exc_info.value)


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(FIXTURE_CATALOG)


# --- fixture catalog ---


def test_fixture_catalog_aliases_in_file_order(catalog: Catalog) -> None:
    assert catalog.aliases() == ["test-chat", "test-single"]


def test_fixture_catalog_preserves_deployment_order(catalog: Catalog) -> None:
    names = [d.name for d in catalog.deployments("test-chat")]
    assert names == ["test-chat.primary", "test-chat.secondary", "test-chat.tertiary"]
    assert [d.name for d in catalog.all_deployments()] == [*names, "test-single.only"]


def test_prices_are_exact_decimals(catalog: Catalog) -> None:
    primary = catalog.deployments("test-chat")[0]
    assert isinstance(primary.input_price_per_1m, Decimal)
    assert primary.input_price_per_1m == Decimal("1.00")
    assert str(primary.input_price_per_1m) == "1.00"


def test_fractional_price_stays_exact(tmp_path: Path) -> None:
    loaded = load_catalog(_single(tmp_path, input_price="0.065"))
    price = loaded.deployments("alias")[0].input_price_per_1m
    assert price == Decimal("0.065")
    assert str(price) == "0.065"


def test_get_unknown_alias_raises_model_not_found(catalog: Catalog) -> None:
    with pytest.raises(GatewayError) as exc_info:
        catalog.get("nope")
    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "model_not_found"


def test_deployment_lookup_by_name(catalog: Catalog) -> None:
    found = catalog.deployment("test-chat.secondary")
    assert found is not None
    assert found.model_id == "vendor-b/model-2"
    assert catalog.deployment("unknown") is None


def test_providers(catalog: Catalog) -> None:
    assert catalog.providers() == {"kodikrouter"}


# --- validation errors ---


def test_unquoted_float_price_rejected(tmp_path: Path) -> None:
    assert "quoted string" in _load_error(_single(tmp_path, input_price=3.00))


def test_int_price_rejected(tmp_path: Path) -> None:
    assert "quoted string" in _load_error(_single(tmp_path, output_price=3))


def test_negative_price_rejected(tmp_path: Path) -> None:
    assert "must not be negative" in _load_error(_single(tmp_path, input_price="-1.00"))


def test_empty_deployments_rejected(tmp_path: Path) -> None:
    path = _write_catalog(tmp_path, {"alias": {"deployments": []}})
    assert "at least 1 item" in _load_error(path)


def test_duplicate_deployment_names_listed(tmp_path: Path) -> None:
    path = _write_catalog(
        tmp_path,
        {
            "first": {"deployments": [_deployment(name="shared")]},
            "second": {"deployments": [_deployment(name="shared")]},
        },
    )
    message = _load_error(path)
    assert "unique" in message
    assert "shared" in message


def test_bad_alias_name_rejected(tmp_path: Path) -> None:
    path = _write_catalog(tmp_path, {"Smart Chat": {"deployments": [_deployment()]}})
    assert "should match pattern" in _load_error(path)


@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        ("kodikrouter/auto", "fallback must be done by the gateway"),
        ("~openai/gpt-luna-latest", "moving alias"),
        ("openai/gpt-oss-20b:batch", "batch-only variant"),
    ],
)
def test_forbidden_model_ids_rejected(tmp_path: Path, model_id: str, expected: str) -> None:
    assert expected in _load_error(_single(tmp_path, model_id=model_id))


# --- file errors ---


def test_missing_file_mentions_path(tmp_path: Path) -> None:
    path = tmp_path / "missing.yaml"
    message = _load_error(path)
    assert "not found" in message
    assert str(path) in message


def test_invalid_yaml_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("models: [\n", encoding="utf-8")
    message = _load_error(path)
    assert "invalid YAML" in message
    assert str(path) in message


# --- duplicate keys ---


DEPLOYMENT_LINES = """\
      - name: {name}
        provider: kodikrouter
        model_id: vendor-a/model-1
        input_price_per_1m: "1.00"
        output_price_per_1m: "2.00"
"""


def _write_text(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "catalog.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _alias_block(alias: str, deployment: str) -> str:
    return f"  {alias}:\n    deployments:\n{DEPLOYMENT_LINES.format(name=deployment)}"


def test_duplicate_alias_block_rejected_with_line(tmp_path: Path) -> None:
    blocks = _alias_block("fast-chat", "one") + _alias_block("fast-chat", "two")
    path = _write_text(tmp_path, "models:\n" + blocks)
    message = _load_error(path)
    assert "duplicate key 'fast-chat' at line 9" in message
    assert str(path) in message


def test_duplicate_deployment_field_rejected_with_line(tmp_path: Path) -> None:
    block = _alias_block("alias", "dep") + "        model_id: vendor-b/model-2\n"
    path = _write_text(tmp_path, "models:\n" + block)
    assert "duplicate key 'model_id' at line 9" in _load_error(path)


def test_merge_key_override_is_not_a_duplicate(tmp_path: Path) -> None:
    block = _alias_block("alias", "dep").replace("- name", "- &base\n        name")
    merged = "      - <<: *base\n        name: other\n"
    loaded = load_catalog(_write_text(tmp_path, "models:\n" + block + merged))
    assert [d.name for d in loaded.deployments("alias")] == ["dep", "other"]


# --- real catalog ---


def test_real_catalog_loads_with_cross_vendor_fallback() -> None:
    real = load_catalog(REAL_CATALOG)
    assert {"smart-chat", "fast-chat", "balanced-chat"} <= set(real.aliases())
    for alias in real.aliases():
        deployments = real.deployments(alias)
        vendors = {d.model_id.split("/", 1)[0] for d in deployments}
        assert len(deployments) >= 2, alias
        assert len(vendors) >= 2, alias
