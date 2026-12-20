"""F4 验收：断点续跑

判定：
1. 授权后生成 3 章，直接 SIGKILL 进程；
2. 重启后 GET /api/projects 显示 3/<总章数>；
3. POST /api/resume 从第 4 章继续，日志含 "resume from chapter 4"。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, issue_license, new_home, run, wait_until


def main():
    home = new_home("f4")
    token = issue_license(home)

    first = Server(home).start()
    project_id = None
    try:
        code, body = first.post("/api/license", {"license": token})
        assert_true(code == 200, f"激活授权失败: {body}")

        code, body = first.post(
            "/api/create",
            {"keywords": ["都市", "重生"], "genre": "都市", "target_words": 60000, "max_chapters": 3},
        )
        assert_true(code == 200, f"创建任务失败: {body}")
        project_id = body["project_id"]

        first.wait_chapters(3, timeout=180)
        first.wait_idle(timeout=180)
    finally:
        first.stop(force=True)  # 模拟进程被杀

    second = Server(home).start()
    try:
        projects = second.get("/api/projects")[1]["projects"]
        target = [p for p in projects if p["id"] == project_id]
        assert_true(bool(target), f"重启后应能列出项目: {projects}")
        summary = target[0]
        assert_true(summary["chapters_done"] == 3, f"应显示 3 章已完成，实际 {summary['chapters_done']}")
        assert_true(summary["chapters_total"] == 6, f"总章数应为 6，实际 {summary['chapters_total']}")

        code, body = second.post("/api/resume", {"project_id": project_id})
        assert_true(code == 200, f"续跑接口失败: {body}")

        second.wait_chapters(6, timeout=240)
        second.wait_idle(timeout=240)

        detail = second.get(f"/api/projects/{project_id}")[1]
        assert_true(detail["chapters_done"] == 6, f"续跑后应有 6 章，实际 {detail['chapters_done']}")

        second.wait_log("resume from chapter 4", timeout=30)
    finally:
        second.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
