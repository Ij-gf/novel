"""F6 验收：失败章保留草稿，后续章节继续

判定：
1. 构造第 5 章校验失败（正文不足 2000 字，触发既有字数硬门槛）；
2. output/<项目>/drafts/chapter_005.draft.txt 存在；
3. 第 6 章继续生成成功；
4. 日志含 skip-and-continue。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, issue_license, new_home, run, wait_until


def main():
    home = new_home("f6")
    token = issue_license(home)
    server = Server(home, env={"GAOJIANG_MOCK_FAIL_CHAPTERS": "5"}).start()
    try:
        assert_true(server.post("/api/license", {"license": token})[0] == 200, "激活授权失败")

        code, body = server.post(
            "/api/create",
            {"keywords": ["都市", "重生"], "genre": "都市", "target_words": 60000},
        )
        assert_true(code == 200, f"创建任务失败: {body}")
        project_id = body["project_id"]

        server.wait_chapters(1, timeout=180)
        server.wait_idle(timeout=300)

        detail = server.get(f"/api/projects/{project_id}")[1]
        numbers = [ch["chapter_number"] for ch in detail["chapters"]]
        assert_true(5 not in numbers, f"第 5 章不应进入正式稿件: {numbers}")
        assert_true(6 in numbers, f"第 6 章应继续生成: {numbers}")
        assert_true(detail["words_done"] > 0, "应有已保存章节")

        draft = home / "output" / project_id / "drafts" / "chapter_005.draft.txt"
        assert_true(draft.exists(), f"失败章草稿不存在: {draft}")
        draft_text = draft.read_text(encoding="utf-8")
        assert_true("草稿" in draft_text and "字数检查" in draft_text, "草稿应记录失败原因")

        server.wait_log("skip-and-continue", timeout=30)
        failures = [int(item["chapter_number"]) for item in detail.get("failures", [])]
        assert_true(5 in failures, f"失败章清单应包含第 5 章: {failures}")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
