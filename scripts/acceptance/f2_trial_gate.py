"""F2 验收：免费试用 3 章闸门

判定：
1. 试用态跑满 3 章后，请求第 4 章返回 402 {"code":"TRIAL_LIMIT"}；
2. 注入有效授权后，同一请求返回 200 并成功落库。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, issue_license, new_home, run


def main():
    home = new_home("f2")
    server = Server(home).start()
    try:
        code, body = server.post(
            "/api/create",
            {"keywords": ["都市", "重生"], "genre": "都市", "target_words": 60000, "max_chapters": 3},
        )
        assert_true(code == 200, f"创建任务失败: {body}")
        project_id = body["project_id"]

        server.wait_chapters(3, timeout=180)
        server.wait_idle(timeout=180)
        status = server.get("/api/status")[1]
        assert_true(status["chapters_done"] == 3, f"试用应只生成 3 章，实际 {status['chapters_done']}")

        code, body = server.post("/api/chapter/generate", {"chapter_number": 4, "project_id": project_id})
        assert_true(code == 402, f"第 4 章应被 402 拦截，实际 {code}: {body}")
        assert_true(body.get("code") == "TRIAL_LIMIT", f"错误码不符: {body}")

        token = issue_license(home)
        code, body = server.post("/api/license", {"license": token})
        assert_true(code == 200, f"激活授权失败: {body}")

        code, body = server.post("/api/chapter/generate", {"chapter_number": 4, "project_id": project_id})
        assert_true(code == 200, f"授权后第 4 章应返回 200，实际 {code}: {body}")
        assert_true(body.get("status") == "success", f"第 4 章未成功: {body}")
        assert_true(int(body.get("version", 0)) >= 1, "第 4 章应有版本号")

        detail = server.get(f"/api/projects/{project_id}")[1]
        assert_true(detail["chapters_done"] == 4, f"应已有 4 章，实际 {detail['chapters_done']}")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
