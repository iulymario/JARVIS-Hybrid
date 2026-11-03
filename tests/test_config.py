import json
import pytest
from jarvis_hybrid.config import CYAN, GOLD, Settings, load_project, save_project


def test_defaults_without_io(tmp_path, monkeypatch):
    monkeypatch.delenv("JARVIS_MODEL", raising=False)
    folder = tmp_path / "absent"
    settings = Settings.from_env(folder)
    assert settings.model == "qwen2.5:7b-instruct"
    assert settings.database.name == "jarvis_memory.sqlite3"
    assert settings.project_config.name == "jarvis_settings.json"
    assert not folder.exists()
    assert (CYAN, GOLD) == ("#00D9FF", "#FFC83D")


def test_model_override(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_MODEL", "custom:4b")
    assert Settings.from_env(tmp_path).model == "custom:4b"
    monkeypatch.setenv("JARVIS_MODEL", " ")
    with pytest.raises(ValueError):
        Settings.from_env(tmp_path)


@pytest.mark.parametrize("content", ["{}", "[]", "null", "broken", '{"project": ""}', '{"project": "."}', '{"project": 2}'])
def test_malformed_config(tmp_path, content):
    config = tmp_path / "settings.json"
    config.write_text(content)
    assert load_project(config) is None
    assert config.read_text() == content


def test_missing_config(tmp_path):
    assert load_project(tmp_path / "missing.json") is None


def test_save_preserves_extra_keys(tmp_path):
    config = tmp_path / "settings.json"
    config.write_text('{"extra": 42}')
    save_project(config, tmp_path)
    assert load_project(config) == tmp_path.resolve()
    assert json.loads(config.read_text())["extra"] == 42


def test_invalid_existing_config_not_overwritten(tmp_path):
    config = tmp_path / "settings.json"
    config.write_text("broken")
    with pytest.raises(ValueError):
        save_project(config, tmp_path)
    assert config.read_text() == "broken"


def test_save_project_ignores_stale_tmp_and_cleans_up(tmp_path):
    config = tmp_path / "jarvis_settings.json"
    stale_tmp = tmp_path / "jarvis_settings.json.tmp"
    stale_tmp.write_text("stale-temp-file", encoding="utf-8")

    save_project(config, tmp_path)
    assert load_project(config) == tmp_path.resolve()

    # Niciun fisier temporar nou nu ramane in director dupa salvare
    leftovers = [
        p.name for p in tmp_path.iterdir()
        if p.name.startswith("jarvis_settings.") and p.name.endswith(".tmp")
        and p != stale_tmp
    ]
    assert leftovers == []


def test_save_and_load_reject_reparse_points(tmp_path, monkeypatch):
    config = tmp_path / "jarvis_settings.json"
    config.write_text(json.dumps({"project": str(tmp_path)}), encoding="utf-8")

    monkeypatch.setattr("jarvis_hybrid.config.is_link_like", lambda p: True)
    assert load_project(config) is None

    with pytest.raises(PermissionError, match="reparse point"):
        save_project(config, tmp_path)
