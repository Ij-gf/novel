"""B-1 验收：整机试用账本（新建项目不能重置试用）

判定：
1. 项目 A 用满 3 章后，整机剩余试用章数为 0；
2. 新建项目 B（/api/create 不带 project_id）返回 402 TRIAL_LIMIT；
3. B 的按章生成、续跑同样 402；
4. 账本损坏时按剩余 0 章处理（fail closed），仍 402；
5. 项目 A 的章节数不因 B 的请求而增加。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, new_home, run


def main():
    home = new_home("f10")
    server = Server(home).start()
    try:
        code, body = server.post(
            "/api/create",
            {"keywords": ["都市", "重生"], "genre": "都市", "target_words": 60000, "max_chapters": 3},
        )
        assert_true(code == 200, f"项目 A 创建失败: {body}")
        project_a = body["project_id"]
        server.wait_chapters(3, timeout=180)
        server.wait_idle(timeout=180)

        status = server.get("/api/status")[1]
        assert_true(status["trial"]["remaining_chapters"] == 0,
                    f"整机剩余应为 0，实际 {status['trial']}")
        assert_true(status["trial"]["chapters_used"] == 3,
                    f"整机已用应为 3，实际 {status['trial']}")

        # 新建项目 B：入口即 402
        code, body = server.post(
            "/api/create",
            {"keywords": ["玄幻"], "genre": "玄幻", "target_words": 60000},
        )
        assert_true(code == 402, f"新建项目 B 应 402，实际 {code}: {body}")
        assert_true(body.get("code") == "TRIAL_LIMIT", f"错误码不符: {body}")

        # 找到项目 B（创建动作本身可能先落目录，但不得生成章节）
        projects = server.get("/api/projects")[1]["projects"]
        project_b = next((item["id"] for item in projects if item["id"] != project_a), None)
        assert_true(project_b is not None, f"应存在新建的项目 B: {projects}")

        code, body = server.post("/api/chapter/generate", {"chapter_number": 1, "project_id": project_b})
        assert_true(code == 402, f"项目 B 按章生成应 402，实际 {code}: {body}")

        code, body = server.post("/api/resume", {"project_id": project_b})
        assert_true(code == 402, f"项目 B 续跑应 402，实际 {code}: {body}")

        detail_a = server.get(f"/api/projects/{project_a}")[1]
        assert_true(detail_a["chapters_done"] == 3, "项目 A 不应被继续生成")

        # 账本损坏 -> fail closed
        ledger_path = Path(home) / "trial" / "trial.json"
        assert_true(ledger_path.exists(), f"试用账本应存在: {ledger_path}")
        ledger_path.write_text(json.dumps({"chapters_used": "bad"}), encoding="utf-8")

        code, body = server.post("/api/chapter/generate", {"chapter_number": 1, "project_id": project_b})
        assert_true(code == 402, f"账本损坏应按剩余 0 章处理（402），实际 {code}: {body}")
        assert_true("0 章" in body.get("message", ""), f"应明确提示按 0 章处理: {body}")

        status = server.get("/api/status")[1]
        assert_true(status["trial"]["valid"] is False, "账本损坏时 valid 应为 false")
        assert_true(status["trial"]["remaining_chapters"] == 0, "账本损坏时剩余章数应为 0")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
