"""F5 验收：单章改写

判定：
1. POST /api/chapter/rewrite 返回 200；
2. 该章 version +1；
3. 重新导出的 txt 含新文本（mock 改写稿带「改写稿」标记）。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, issue_license, new_home, run


def main():
    home = new_home("f5")
    token = issue_license(home)
    server = Server(home).start()
    try:
        assert_true(server.post("/api/license", {"license": token})[0] == 200, "激活授权失败")

        code, body = server.post(
            "/api/create",
            {"keywords": ["都市", "重生"], "genre": "都市", "target_words": 60000, "max_chapters": 1},
        )
        assert_true(code == 200, f"创建任务失败: {body}")
        project_id = body["project_id"]
        server.wait_chapters(1, timeout=180)
        server.wait_idle(timeout=180)

        detail = server.get(f"/api/projects/{project_id}")[1]
        before = {ch["chapter_number"]: ch["version"] for ch in detail["chapters"]}
        assert_true(before.get(1) == 1, f"第 1 章初始版本应为 1，实际 {before}")

        code, body = server.post(
            "/api/chapter/rewrite",
            {"chapter_number": 1, "instruction": "加强章末钩子，对话更口语化", "project_id": project_id},
        )
        assert_true(code == 200, f"改写应返回 200，实际 {code}: {body}")
        assert_true(body.get("status") == "success", f"改写未成功: {body}")
        assert_true(body.get("version") == 2, f"改写后版本应为 2，实际 {body.get('version')}")

        detail = server.get(f"/api/projects/{project_id}")[1]
        after = {ch["chapter_number"]: ch["version"] for ch in detail["chapters"]}
        assert_true(after.get(1) == 2, f"数据库版本应为 2，实际 {after}")

        chapter_dir = home / "output" / project_id / "章节"
        files = sorted(chapter_dir.glob("第001章_*.txt"))
        assert_true(bool(files), f"未找到第 1 章导出文件: {list(chapter_dir.glob('*.txt'))}")
        text = files[0].read_text(encoding="utf-8")
        assert_true("改写稿" in text, "重新导出的 txt 应包含改写后的新文本")
        assert_true(text.splitlines()[0].startswith("【AI生成内容】"), "导出首行必须保留 AI 生成标识")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
