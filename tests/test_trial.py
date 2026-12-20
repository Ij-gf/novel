"""B-1：整机试用账本（跨项目累计、fail closed、授权不受限）"""

import asyncio
import json
import sys

import pytest

from conftest import make_license
from core.trial import TrialLedger
from web.app import NovelWebCreator, TrialLimitError


def test_trial_ledger_counts_machine_wide(tmp_path):
    ledger = TrialLedger(tmp_path / "trial", max_chapters=3, max_words=10000)
    ledger.ensure_initialized()
    assert ledger.snapshot()["remaining_chapters"] == 3

    assert ledger.allows(2500)[0] is True
    for _ in range(3):
        assert ledger.charge(2500) is True

    assert ledger.allows(2500) == (False, "TRIAL_CHAPTERS_EXHAUSTED")
    snapshot = ledger.snapshot()
    assert snapshot["chapters_used"] == 3
    assert snapshot["remaining_chapters"] == 0


def test_trial_ledger_words_gate(tmp_path):
    ledger = TrialLedger(tmp_path / "trial", max_chapters=3, max_words=10000)
    ledger.ensure_initialized()
    ledger.charge(9000)
    assert ledger.allows(2500) == (False, "TRIAL_WORDS_EXHAUSTED")


def test_trial_ledger_missing_fails_closed(tmp_path):
    """账本被删除（但首次运行标记还在）→ 剩余 0，不被自动重建"""
    ledger = TrialLedger(tmp_path / "trial")
    ledger.ensure_initialized()
    ledger.path.unlink()

    assert ledger.load() is None
    assert ledger.allows()[0] is False
    ledger.ensure_initialized()
    assert not ledger.path.exists(), "不得自动重建账本"
    assert ledger.snapshot()["remaining_chapters"] == 0


def test_trial_ledger_corrupt_fails_closed(tmp_path):
    ledger = TrialLedger(tmp_path / "trial")
    ledger.ensure_initialized()
    ledger.path.write_text("{not-json", encoding="utf-8")

    assert ledger.load() is None
    assert ledger.allows()[0] is False
    assert ledger.snapshot()["valid"] is False
    assert ledger.snapshot()["remaining_chapters"] == 0


def test_trial_ledger_hmac_detects_tamper(tmp_path):
    """手改 chapters_used 归零 / 换机器码 / 坏 HMAC 都必须 fail closed"""
    ledger = TrialLedger(tmp_path / "trial", max_chapters=3, max_words=10000)
    ledger.ensure_initialized()
    ledger.charge(2500)
    ledger.charge(2500)
    ledger.charge(2500)
    assert ledger.snapshot()["remaining_chapters"] == 0

    original = json.loads(ledger.path.read_text(encoding="utf-8"))
    assert len(original["hmac"]) == 64
    assert original["machine"] == ledger.machine

    tampered = dict(original, chapters_used=0, words_used=0)
    ledger.path.write_text(json.dumps(tampered), encoding="utf-8")
    assert ledger.load() is None
    assert ledger.allows()[0] is False

    broken = dict(original, hmac="0" * 64)
    ledger.path.write_text(json.dumps(broken), encoding="utf-8")
    assert ledger.allows()[0] is False

    foreign = dict(original, machine="AAAA-BBBB-CCCC-DDDD")
    ledger.path.write_text(json.dumps(foreign), encoding="utf-8")
    assert ledger.allows()[0] is False


def test_trial_dir_override_requires_test_mode(home, tmp_path, monkeypatch):
    from core.trial import default_trial_dir

    monkeypatch.delenv("GAOJIANG_TEST_MODE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "fake_home"))
    monkeypatch.setenv("GAOJIANG_TRIAL_DIR", str(tmp_path / "override"))
    if not sys.platform.startswith("win"):
        assert str(default_trial_dir()) != str(tmp_path / "override")
        assert str(default_trial_dir()).endswith(".gaojiang")

    monkeypatch.setenv("GAOJIANG_TEST_MODE", "1")
    assert str(tmp_path / "override") == str(default_trial_dir())


def test_trial_dir_override_ignored_in_distribution(home, tmp_path, monkeypatch):
    from core import build_info
    from core.trial import default_trial_dir

    monkeypatch.setenv("GAOJIANG_TEST_MODE", "1")
    monkeypatch.setenv("GAOJIANG_TRIAL_DIR", str(tmp_path / "override"))
    monkeypatch.setenv("HOME", str(tmp_path / "fake_home"))
    monkeypatch.setattr(build_info, "DISTRIBUTION", True)
    path = str(default_trial_dir())
    assert path != str(tmp_path / "override")
    assert str(tmp_path / "fake_home") in path


def test_trial_legacy_dir_migrated(tmp_path, monkeypatch):
    """旧目录 ~/.gaojang 应迁移到 ~/.gaojiang 并删除旧目录"""
    user_home = tmp_path / "user"
    user_home.mkdir()
    monkeypatch.setenv("HOME", str(user_home))
    monkeypatch.delenv("GAOJIANG_TRIAL_DIR", raising=False)
    monkeypatch.delenv("GAOJIANG_TEST_MODE", raising=False)

    legacy = user_home / ".gaojang"
    legacy.mkdir()
    old = TrialLedger(legacy)
    old.ensure_initialized()
    old.charge(2500)

    ledger = TrialLedger()
    assert not legacy.exists(), "迁移后旧目录应删除"
    assert ledger.path.exists()
    assert ledger.directory.name == ".gaojiang"
    assert ledger.snapshot()["chapters_used"] == 1


def test_ledger_unavailable_degrades_gracefully(tmp_path, monkeypatch):
    """N7：账户目录被文件占位 / 不可写时不得崩溃，降级为剩余 0 章"""
    fake_home = tmp_path / "blocked"
    fake_home.mkdir()
    (fake_home / ".gaojiang").write_text("occupied-by-file", encoding="utf-8")
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.delenv("GAOJIANG_TRIAL_DIR", raising=False)
    monkeypatch.delenv("GAOJIANG_TEST_MODE", raising=False)

    ledger = TrialLedger()
    ledger.ensure_initialized()  # 不应抛异常

    assert ledger.load() is None
    assert ledger.allows()[0] is False
    snapshot = ledger.snapshot()
    assert snapshot["valid"] is False
    assert snapshot["reason"] == "LEDGER_UNAVAILABLE"
    assert snapshot["remaining_chapters"] == 0
    assert "0 章" in snapshot["message"]


def test_ledger_unavailable_does_not_block_service(home, tmp_path, monkeypatch):
    from web.app import NovelWebCreator

    blocked = tmp_path / "blocked_home"
    blocked.mkdir()
    (blocked / ".gaojiang").write_text("occupied", encoding="utf-8")
    monkeypatch.setenv("HOME", str(blocked))
    monkeypatch.delenv("GAOJIANG_TRIAL_DIR", raising=False)
    monkeypatch.delenv("GAOJIANG_TEST_MODE", raising=False)

    service = NovelWebCreator(home)  # 服务必须能启动
    status = service.status()
    assert status["trial"]["valid"] is False
    assert status["trial"]["reason"] == "LEDGER_UNAVAILABLE"
    assert "0 章" in status["trial"]["message"]
    assert service._trial_allows()[0] is False

    # 授权用户不受账本不可用影响
    assert service.license.activate(make_license(home)).valid is True
    assert service._trial_allows()[0] is True


def test_new_project_cannot_reset_trial(service):
    """项目 A 用满 3 章后，新建项目 B 必须在入口被 402 拦截"""
    project_a = service.projects.create(["都市"], "都市", 60000)
    first = asyncio.run(service.run_pipeline(project_a, max_chapters=3))
    assert first["chapters"] == 3
    assert service.trial.snapshot()["remaining_chapters"] == 0

    project_b = service.projects.create(["玄幻"], "玄幻", 60000)
    with pytest.raises(TrialLimitError):
        asyncio.run(service.start_novel(_task(project_b)))

    with pytest.raises(TrialLimitError):
        asyncio.run(service.generate_single_chapter(project_b, 1))

    with pytest.raises(TrialLimitError):
        asyncio.run(service.resume(project_b))

    # run_pipeline 内部同样被拦，不会偷偷生成
    result = asyncio.run(service.run_pipeline(project_b, max_chapters=6))
    assert result["chapters"] == 0
    assert result["status"] == "trial_limit"


def test_license_bypasses_trial(service, home):
    project_id = service.projects.create(["都市"], "都市", 60000)
    assert service.license.activate(make_license(home)).valid is True
    result = asyncio.run(service.run_pipeline(project_id, max_chapters=6))
    assert result["chapters"] == 6
    assert service.trial.snapshot()["chapters_used"] == 6


def _task(project_id: str):
    from web.app import NovelTask

    return NovelTask(project_id=project_id)
