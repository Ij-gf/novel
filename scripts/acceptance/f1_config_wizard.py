"""F1 验收：首次启动配置向导

判定：
1. 删除 config.yaml 后启动，GET / 返回含「配置向导」的 HTML；
2. 错误 Key 返回 401 且中文错误明确；
3. POST /api/config 成功后 GET /api/status 返回 configured:true；
4. Key 只落本机 config.yaml（权限 600），接口不回显 Key。
"""

import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, new_home, run


def main():
    home = new_home("f1")
    server = Server(home).start()
    try:
        status = server.get("/api/status")[1]
        assert_true(status["configured"] is False, "首次启动不应视为已配置")

        code, body = server.get("/")
        html = body.get("raw", "")
        assert_true(code == 200 and "配置向导" in html, "首页应包含「配置向导」")
        assert_true(not (home / "config.yaml").exists(), "此时不应存在 config.yaml")

        code, body = server.post("/api/config", {"api_key": "bad-key", "mock": True})
        assert_true(code == 401, f"错误 Key 应返回 401，实际 {code}")
        assert_true(body.get("code") == "INVALID_API_KEY", f"错误码不符: {body}")
        assert_true("Key" in body.get("message", ""), f"应有明确中文提示: {body}")

        good_key = "sk-" + "a" * 32
        code, body = server.post(
            "/api/config",
            {"api_key": good_key, "mock": True, "output_dir": str(home / "output")},
        )
        assert_true(code == 200, f"保存配置应成功，实际 {code}: {body}")

        status = server.get("/api/status")[1]
        assert_true(status["configured"] is True, "保存后 configured 应为 true")
        assert_true(status["config"]["api_key_set"] is True, "api_key_set 应为 true")
        assert_true(status["mode"] == "mock", "离线模式下 mode 应为 mock")

        config_path = home / "config.yaml"
        assert_true(config_path.exists(), "config.yaml 应写入本机")
        assert_true(good_key in config_path.read_text(encoding="utf-8"), "Key 应只写入本机配置")
        if os.name != "nt":
            mode = stat.S_IMODE(config_path.stat().st_mode)
            assert_true(mode == 0o600, f"config.yaml 权限应为 600，实际 {oct(mode)}")

        public = server.get("/api/config")[1]
        assert_true(not public.get("api_key") and public.get("api_key_set") is True,
                    f"接口不得回显密钥: {public}")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
