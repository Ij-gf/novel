"""F7 验收：合规导出（显式 + 隐式标识）

判定：
1. 导出目录每章首行含「AI生成」标识；
2. metadata.json 含 AIGC 字段；
3. 无法确认的标准字段标注「待核实」，不编造。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, issue_license, new_home, run


def main():
    home = new_home("f7")
    token = issue_license(home)
    server = Server(home).start()
    try:
        assert_true(server.post("/api/license", {"license": token})[0] == 200, "激活授权失败")
        code, body = server.post(
            "/api/create",
            {"keywords": ["都市", "重生"], "genre": "都市", "target_words": 60000, "max_chapters": 2},
        )
        assert_true(code == 200, f"创建任务失败: {body}")
        project_id = body["project_id"]
        server.wait_chapters(2, timeout=180)
        server.wait_idle(timeout=180)

        output_dir = home / "output" / project_id
        files = sorted((output_dir / "章节").glob("*.txt"))
        assert_true(len(files) == 2, f"应导出 2 章，实际 {len(files)}")
        for path in files:
            first_line = path.read_text(encoding="utf-8").splitlines()[0]
            assert_true("AI生成" in first_line, f"{path.name} 首行缺少显式 AI 标识: {first_line}")

        metadata_path = output_dir / "metadata.json"
        assert_true(metadata_path.exists(), "缺少 metadata.json（隐式标识）")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        aigc = metadata.get("AIGC", {})
        assert_true(aigc.get("isAIGenerated") is True, f"AIGC.isAIGenerated 应为 true: {aigc}")
        assert_true(aigc.get("label") == "AI生成", f"AIGC.label 应为「AI生成」: {aigc}")
        assert_true(aigc.get("reservedCode1") == "待核实", "不确定字段必须标注「待核实」")
        assert_true(any("标识办法" in item for item in aigc.get("standard", [])), "应写明标识依据")
        assert_true(len(metadata.get("chapters", [])) == 2, "metadata 应逐章列出文件")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
