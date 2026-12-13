"""Tests for the checks and cleanup run by the application lifespan on startup."""

import logging
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import SecretStr

from app import main
from app.config import Settings
from tests.conftest import TEST_CATALOG_PATH


async def test_startup_fails_without_key_pepper(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings
) -> None:
    settings = test_settings.model_copy(update={"key_pepper": SecretStr("")})
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    app = main.create_app()

    with pytest.raises(RuntimeError, match="KEY_PEPPER must be set") as exc_info:
        async with app.router.lifespan_context(app):
            pytest.fail("lifespan must not start without KEY_PEPPER")

    assert "secrets.token_urlsafe(32)" in str(exc_info.value)


def test_missing_admin_token_only_warns(
    test_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    settings = test_settings.model_copy(update={"admin_token": SecretStr("")})

    with caplog.at_level(logging.WARNING, logger="app.main"):
        main._check_secrets_or_fail(settings)

    assert any(
        r.levelno == logging.WARNING and "ADMIN_TOKEN is not set" in r.getMessage()
        for r in caplog.records
    )


async def test_unknown_catalog_provider_fails_before_building_clients(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings, tmp_path: Path
) -> None:
    catalog_path = tmp_path / "catalog.yaml"
    catalog_path.write_text(
        TEST_CATALOG_PATH.read_text().replace("provider: kodikrouter", "provider: nowhere", 1)
    )
    settings = test_settings.model_copy(update={"catalog_path": catalog_path})
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    build_registry = Mock(side_effect=AssertionError("registry must not be built"))
    monkeypatch.setattr(main, "build_registry", build_registry)
    fake_engine = Mock(dispose=AsyncMock())
    monkeypatch.setattr(main, "engine", fake_engine)
    app = main.create_app()

    with pytest.raises(RuntimeError, match=r"unknown providers: \['nowhere'\]"):
        async with app.router.lifespan_context(app):
            pytest.fail("lifespan must not start with an unknown provider")

    build_registry.assert_not_called()
    fake_engine.dispose.assert_awaited_once()


def test_placeholder_admin_token_warns(
    test_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    settings = test_settings.model_copy(update={"admin_token": SecretStr("change-me")})

    with caplog.at_level(logging.WARNING, logger="app.main"):
        main._check_secrets_or_fail(settings)

    assert any(
        r.levelno == logging.WARNING and "change-me" in r.getMessage() for r in caplog.records
    )
