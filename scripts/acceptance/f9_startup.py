"""F9 验收：一键启动脚本

判定：
1. start.bat / start.sh 存在且指向 scripts/launch.py；
2. 执行 launch.py 后 /api/status 返回 ok，首页可访问；
3. 无 config.yaml 也能启动（首次进入配置向导）。

说明：Windows 双击与 PyInstaller 产物需机主在 Windows 上人工确认（见交付说明）。
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, assert_true, new_home, run, wait_until


def main():
    bat = ROOT / "start.bat"
    sh = ROOT / "start.sh"
    assert_true(bat.exists(), "缺少 start.bat")
    assert_true("scripts\\launch.py" in bat.read_text(encoding="utf-8"), "start.bat 未调用 launch.py")
    assert_true("chcp 65001" in bat.read_text(encoding="utf-8"), "start.bat 应设置 UTF-8 代码页")
    assert_true(sh.exists(), "缺少 start.sh")
    assert_true("scripts/launch.py" in sh.read_text(encoding="utf-8"), "start.sh 未调用 launch.py")

    home = new_home("f9")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    env = os.environ.copy()
    env["GAOJIANG_HOME"] = str(home)
    env["GAOJIANG_MOCK"] = "1"
    env["GAOJIANG_TEST_MODE"] = "1"
    env["GAOJIANG_TRIAL_DIR"] = str(home / "trial")

    log_file = open(home / "launch.log", "w", encoding="utf-8")
    proc = subprocess.Popen(
        [PYTHON, str(ROOT / "scripts" / "launch.py"), "--no-browser", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        def ready():
            if proc.poll() is not None:
                raise RuntimeError("launch.py 提前退出，见 launch.log")
            try:
                return httpx.get(f"http://127.0.0.1:{port}/api/status", timeout=2).status_code == 200
            except Exception:
                return False

        wait_until(ready, timeout=45, message="launch.py 启动服务")
        status = httpx.get(f"http://127.0.0.1:{port}/api/status", timeout=5).json()
        assert_true(status.get("ok") is True, f"/api/status 应返回 ok: {status}")
        assert_true(status.get("configured") is False, "无 config.yaml 时应引导配置向导")

        html = httpx.get(f"http://127.0.0.1:{port}/", timeout=5).text
        assert_true("配置向导" in html, "首页应包含配置向导")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()


if __name__ == "__main__":
    raise SystemExit(run(main))
