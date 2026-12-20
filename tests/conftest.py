"""pytest 公共夹具：全部测试都在临时 GAOJIANG_HOME 中运行，不污染仓库"""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def write_config(home: Path, **mock_overrides) -> Path:
    from core.config import Config

    config = Config(str(home / "config.yaml"))
    mock = {"enabled": True, "chapter_delay": 0.0, "fail_chapters": []}
    mock.update(mock_overrides)
    config.update({"mock": mock})
    return config.save()


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("GAOJIANG_HOME", str(tmp_path))
    monkeypatch.setenv("GAOJIANG_MOCK", "1")
    monkeypatch.setenv("GAOJIANG_TRIAL_DIR", str(tmp_path / "trial"))
    monkeypatch.setenv("GAOJIANG_TEST_MODE", "1")
    monkeypatch.delenv("GAOJIANG_MOCK_FAIL_CHAPTERS", raising=False)
    return tmp_path


@pytest.fixture()
def service(home):
    from web.app import NovelWebCreator

    return NovelWebCreator(home)


def make_license(home: Path, machine: str = None) -> str:
    from core.license import LicenseManager, build_payload, machine_code
    from license.devtools import ensure_dev_keypair, sign_payload

    manager = LicenseManager(home)
    private_hex, _ = ensure_dev_keypair(manager)
    payload = build_payload(machine or machine_code(), "standard", buyer="pytest", amount=149)
    return sign_payload(payload, private_hex)


def read_lines(path: Path):
    return path.read_text(encoding="utf-8").splitlines()
