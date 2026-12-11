"""Tests for the secret checks run by the application lifespan on startup."""

import logging

import pytest
from pydantic import SecretStr

from app import main
from app.config import Settings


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
