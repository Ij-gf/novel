"""F2 / F4 / F5 / F6 / F7：生成流水线、试用闸门、断点续跑、单章改写、失败留稿、合规导出"""

import asyncio
import json

import pytest

from conftest import make_license, write_config
from core.license import LicenseManager
from web.app import NovelWebCreator, TrialLimitError


def _new_project(service):
    return service.projects.create(["都市", "重生"], "都市", 60000)


def test_pipeline_exports_with_compliance_metadata(service, home):
    project_id = _new_project(service)
    result = asyncio.run(service.run_pipeline(project_id, max_chapters=2))

    assert result["status"] == "completed"
    assert result["chapters"] == 2

    output_dir = home / "output" / project_id
    chapter_files = sorted((output_dir / "章节").glob("*.txt"))
    assert len(chapter_files) == 2
    for path in chapter_files:
        first_line = path.read_text(encoding="utf-8").splitlines()[0]
        assert "AI生成" in first_line

    metadata = json.loads((output_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["AIGC"]["isAIGenerated"] is True
    assert metadata["AIGC"]["label"] == "AI生成"
    assert metadata["AIGC"]["reservedCode1"] == "待核实"
    assert len(metadata["chapters"]) == 2

    # 质量门槛未被放松：章节字数仍在 2000-3000
    for chapter in service.projects.kv(project_id).get_all_chapters():
        assert 2000 <= chapter["word_count"] <= 3000


def test_resume_continues_from_completed_chapter(service, home):
    assert service.license.activate(make_license(home)).valid is True
    project_id = _new_project(service)
    first = asyncio.run(service.run_pipeline(project_id, max_chapters=2))
    assert first["chapters"] == 2

    second = asyncio.run(service.run_pipeline(project_id, resume=True))
    assert second["chapters"] == 6
    assert any("resume from chapter 3" in event for event in service.events)

    numbers = [ch["plan"]["chapter_number"] for ch in service.projects.kv(project_id).get_all_chapters()]
    assert numbers == [1, 2, 3, 4, 5, 6]


def test_trial_gate_blocks_fourth_chapter(service, home):
    project_id = _new_project(service)
    asyncio.run(service.run_pipeline(project_id, max_chapters=3))

    with pytest.raises(TrialLimitError):
        asyncio.run(service.generate_single_chapter(project_id, 4))

    token = make_license(home)
    assert service.license.activate(token).valid is True

    result = asyncio.run(service.generate_single_chapter(project_id, 4))
    assert result["status"] == "success"
    assert result["version"] == 1


def test_trial_marks_project_status(service):
    project_id = _new_project(service)
    result = asyncio.run(service.run_pipeline(project_id))
    assert result["status"] == "trial_limit"
    assert result["chapters"] == 3
    assert service.projects.summary(project_id)["status"] == "trial_limit"


def test_rewrite_increments_version_and_reexports(service, home):
    project_id = _new_project(service)
    asyncio.run(service.run_pipeline(project_id, max_chapters=1))
    before = service.projects.kv(project_id).get_chapter(1)
    assert before["version"] == 1

    result = asyncio.run(service.rewrite_chapter(project_id, 1, "加强章末钩子，对话更口语化"))
    assert result["status"] == "success"
    assert result["version"] == 2

    chapter_file = next((home / "output" / project_id / "章节").glob("第001章_*.txt"))
    text = chapter_file.read_text(encoding="utf-8")
    assert "改写稿" in text
    assert text.splitlines()[0].startswith("【AI生成内容】")


def test_failed_chapter_keeps_draft_and_continues(home):
    write_config(home, fail_chapters=[5])
    service = NovelWebCreator(home)
    assert service.license.activate(make_license(home)).valid is True
    project_id = _new_project(service)

    result = asyncio.run(service.run_pipeline(project_id))

    assert 5 in result["failed_chapters"]
    numbers = [ch["plan"]["chapter_number"] for ch in service.projects.kv(project_id).get_all_chapters()]
    assert 5 not in numbers
    assert 6 in numbers

    draft = home / "output" / project_id / "drafts" / "chapter_005.draft.txt"
    assert draft.exists()
    assert "草稿" in draft.read_text(encoding="utf-8")
    assert any("skip-and-continue" in event for event in service.events)


def test_license_file_is_local_and_trial_limits_after_restart(home):
    """授权写在本机 license.key，新进程重新读取即可解锁（离线、无服务端）"""
    from conftest import make_license as issue

    first = NovelWebCreator(home)
    assert first.license.activate(issue(home)).valid is True
    assert (home / "data" / "license.key").exists()

    second = NovelWebCreator(home)
    assert second.license.status()["licensed"] is True
    assert LicenseManager(home).entitlement()["max_chapters"] is None
