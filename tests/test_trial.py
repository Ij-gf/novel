"""B-1：整机试用账本（跨项目累计、fail closed、授权不受限）"""

import asyncio
import json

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
