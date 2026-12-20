"""一键启动：起本地服务并自动打开浏览器（F9）

用法：
    python scripts/launch.py               # 默认 127.0.0.1:8000
    python scripts/launch.py --port 8123   # 指定端口
    python scripts/launch.py --no-browser  # 不自动开浏览器（CI / 自测）
"""

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _pick_port(preferred: int) -> int:
    """端口被占用时自动向后找一个可用端口"""
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit(f"找不到可用端口（从 {preferred} 开始尝试 20 个）")


def main() -> int:
    parser = argparse.ArgumentParser(description="稿匠 · 本地启动器")
    parser.add_argument("--host", default="127.0.0.1", help="仅支持本机回环地址")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    # 服务无远程鉴权，强制只绑定本机回环地址（S-2）
    host = "127.0.0.1"
    if args.host not in ("127.0.0.1", "localhost"):
        print(f"[警告] 出于安全考虑忽略 --host {args.host}，服务只监听 127.0.0.1")

    # 必须在 import web.app 之前设置，确保服务读到同一个运行目录
    os.environ.setdefault("GAOJIANG_HOME", str(ROOT_DIR))

    import uvicorn

    from web.app import app, get_creator

    service = get_creator()
    port = _pick_port(args.port)
    url = f"http://{host}:{port}"

    print("=" * 56)
    print("稿匠 · AI 小说创作工作台（本地授权版）")
    print(f"运行目录 : {service.home}")
    print(f"配置模式 : {'离线 mock' if service.mock else 'DeepSeek'}")
    print(f"访问地址 : {url}")
    print("关闭本窗口即停止服务；已生成的章节会落库，可断点续跑。")
    print("=" * 56)

    if not args.no_browser:
        def _open():
            time.sleep(1.5)
            try:
                webbrowser.open(url)
            except Exception:
                pass

        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run(app, host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
