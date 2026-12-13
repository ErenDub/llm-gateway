"""Tests for scripts/init_env.py, which creates .env and generates the local secrets."""

import importlib.util
import shutil
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "init_env.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("init_env", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def init_env() -> ModuleType:
    return _load_script()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A fake repo root holding a copy of the real .env.example."""
    shutil.copyfile(REPO_ROOT / ".env.example", tmp_path / ".env.example")
    return tmp_path


def _values(path: Path) -> dict[str, str]:
    lines = path.read_text().splitlines()
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {name: value for name, value in pairs}


def test_creates_env_from_example_and_changes_only_the_secrets(
    init_env: ModuleType, root: Path
) -> None:
    init_env.main(root)

    example = (root / ".env.example").read_text().splitlines()
    created = (root / ".env").read_text().splitlines()
    changed = [new.split("=")[0] for old, new in zip(example, created, strict=True) if old != new]
    assert changed == ["ADMIN_TOKEN", "KEY_PEPPER"]


@pytest.mark.parametrize("weak", ["", "change-me", '"change-me"', "''", "   "])
def test_generates_both_secrets_when_empty_or_placeholder(
    init_env: ModuleType, root: Path, weak: str
) -> None:
    (root / ".env").write_text(f"ADMIN_TOKEN={weak}\nKEY_PEPPER={weak}\n")

    init_env.main(root)

    values = _values(root / ".env")
    assert len(values["ADMIN_TOKEN"]) == 43  # token_urlsafe(32)
    assert len(values["KEY_PEPPER"]) == 43
    assert values["ADMIN_TOKEN"] != values["KEY_PEPPER"]


def test_appends_missing_secrets(init_env: ModuleType, root: Path) -> None:
    (root / ".env").write_text("# mine\nLOG_LEVEL=DEBUG")  # no trailing newline

    init_env.main(root)

    content = (root / ".env").read_text()
    assert content.startswith("# mine\nLOG_LEVEL=DEBUG\nADMIN_TOKEN=")
    assert len(_values(root / ".env")["KEY_PEPPER"]) == 43


def test_keeps_existing_values(
    init_env: ModuleType, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    content = "ADMIN_TOKEN=my-token\nKEY_PEPPER=my-pepper\nKODIKROUTER_API_KEY=sk-x\n"
    (root / ".env").write_text(content)

    init_env.main(root)

    out = capsys.readouterr().out
    assert (root / ".env").read_text() == content
    assert "ADMIN_TOKEN: kept" in out
    assert "KEY_PEPPER: kept" in out
    assert "my-token" in out
    assert "my-pepper" not in out
    assert "sk-x" not in out
    assert "KODIKROUTER_API_KEY is empty" not in out


def test_leaves_other_lines_byte_for_byte(init_env: ModuleType, root: Path) -> None:
    before = (
        b"# ADMIN_TOKEN=change-me (comment)\r\n"
        b"\r\n"
        b"KODIKROUTER_API_KEY=change-me\r\n"
        b"ADMIN_TOKEN=change-me  # console login\r\n"
        b"  SPACED = value \r\n"
        b"KEY_PEPPER= # generate me\r\n"
    )
    (root / ".env").write_bytes(before)

    init_env.main(root)

    old = before.split(b"\r\n")
    new = (root / ".env").read_bytes().split(b"\r\n")
    assert len(new) == len(old)
    assert [new[i] for i in (0, 1, 2, 4, 6)] == [old[i] for i in (0, 1, 2, 4, 6)]
    assert new[3].startswith(b"ADMIN_TOKEN=") and new[3].endswith(b"  # console login")
    assert new[5].startswith(b"KEY_PEPPER=") and new[5].endswith(b" # generate me")
    assert b"change-me" not in new[3]


def test_second_run_changes_nothing(
    init_env: ModuleType, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_env.main(root)
    first = (root / ".env").read_bytes()
    assert "ADMIN_TOKEN: generated" in capsys.readouterr().out

    init_env.main(root)

    out = capsys.readouterr().out
    assert (root / ".env").read_bytes() == first
    assert "ADMIN_TOKEN: kept" in out
    assert "KEY_PEPPER: kept" in out


def test_default_root_does_not_depend_on_working_directory(
    init_env: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert init_env.ROOT == REPO_ROOT


def test_prints_token_and_reminders(
    init_env: ModuleType, root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_env.main(root)

    out = capsys.readouterr().out
    assert _values(root / ".env")["ADMIN_TOKEN"] in out
    assert "KODIKROUTER_API_KEY is empty" in out
    assert "restart" in out
