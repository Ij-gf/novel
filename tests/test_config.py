"""F1：配置加载、模板兜底与配置向导校验"""

import asyncio
import os
import stat

from conftest import write_config
from core.config import Config
from core.settings import SettingsManager


def test_missing_config_falls_back_to_defaults(tmp_path, monkeypatch):
    monkeypatch.delenv("GAOJIANG_MOCK", raising=False)
    config = Config(str(tmp_path / "config.yaml"))
    assert config.missing is True
    assert config.is_configured is False
    assert config.trial_max_chapters == 3
    assert config.trial_max_words == 10000
    # 关键字段齐全，服务不会因为缺配置而崩溃
    assert config.pro_model
    assert config.verification_dimensions
    assert config.output_dir == tmp_path / "output"


def test_save_and_reload_keeps_key_local(home):
    config = Config(str(home / "config.yaml"))
    config.update({"deepseek": {"api_key": "sk-" + "b" * 32}, "mock": {"enabled": True}})
    path = config.save()

    assert path.exists()
    assert "sk-" in path.read_text(encoding="utf-8")
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600

    reloaded = Config(str(path))
    assert reloaded.deepseek_api_key.startswith("sk-")
    assert reloaded.to_dict(mask_secrets=True)["deepseek"]["api_key"] == ""
    assert reloaded.to_dict(mask_secrets=True)["deepseek"]["api_key_set"] is True


def test_env_var_reference(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_TEST_KEY", "sk-from-env-1234567890")
    path = tmp_path / "config.yaml"
    path.write_text(
        "deepseek:\n  api_key: ${MY_TEST_KEY}\n  base_url: https://api.deepseek.com/v1\n",
        encoding="utf-8",
    )
    config = Config(str(path))
    assert config.deepseek_api_key == "sk-from-env-1234567890"


def test_wizard_rejects_bad_key(home):
    settings = SettingsManager(home)
    ok, body, status = asyncio.run(settings.save({"api_key": "bad-key", "mock": True}))
    assert ok is False
    assert status == 401
    assert body["code"] == "INVALID_API_KEY"
    assert "Key" in body["message"]


def test_wizard_saves_good_key(home):
    settings = SettingsManager(home)
    good_key = "sk-" + "c" * 32
    ok, body, status = asyncio.run(settings.save({"api_key": good_key, "mock": True}))
    assert ok is True and status == 200
    assert body["configured"] is True
    assert body["api_key_set"] is True
    assert body["mode"] == "mock"
    assert "api_key" not in body

    reloaded = SettingsManager(home)
    assert reloaded.config.deepseek_api_key == good_key


def test_offline_mode_without_key(home):
    settings = SettingsManager(home)
    ok, body, status = asyncio.run(settings.save({"mock": True}))
    assert ok is True
    assert body["configured"] is True
    assert body["mode"] == "mock"


def test_mock_mode_when_no_key(home):
    write_config(home)
    settings = SettingsManager(home)
    assert settings.mock_mode is True
