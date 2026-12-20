"""验收脚本公共工具（仅用于本地自测，不参与运行时）

每个 fX_*.py 都是独立可执行的脚本：退出码 0 = 通过，非 0 = 失败。
"""

import os
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
PYTHON = sys.executable
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def new_home(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=f"gaojiang_{prefix}_"))


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def issue_license(home: Path, machine: str = None, edition: str = "standard") -> str:
    """用本机开发密钥签发一张绑定当前机器码的许可证"""
    from core.license import LicenseManager, build_payload, machine_code
    from license.devtools import ensure_dev_keypair, sign_payload

    manager = LicenseManager(home)
    private_hex, _public_hex = ensure_dev_keypair(manager)
    payload = build_payload(machine or machine_code(), edition=edition, buyer="验收用例", amount=149)
    return sign_payload(payload, private_hex)


def wait_until(fn, timeout: float = 60, interval: float = 0.2, message: str = ""):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(interval)
    raise TimeoutError(f"等待超时: {message} (last={last})")


class Server:
    """以子进程方式启动真实 uvicorn 服务，便于做「杀进程 / 重启」类验收"""

    def __init__(self, home: Path, env: dict = None):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.port = free_port()
        self.env_extra = env or {}
        self.proc = None
        self._log_file = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, timeout: float = 60):
        env = os.environ.copy()
        env["GAOJIANG_HOME"] = str(self.home)
        env["GAOJIANG_MOCK"] = "1"
        # 整机试用账本隔离：仅开发版 + TEST_MODE 生效（发行版会忽略）
        env["GAOJIANG_TEST_MODE"] = "1"
        env["GAOJIANG_TRIAL_DIR"] = str(self.home / "trial")
        env.pop("GAOJIANG_MOCK_FAIL_CHAPTERS", None)
        env.update(self.env_extra)
        if "GAOJIANG_TRIAL_DIR" in self.env_extra:
            env["GAOJIANG_TRIAL_DIR"] = self.env_extra["GAOJIANG_TRIAL_DIR"]

        self._log_file = open(self.home / "server.log", "a", encoding="utf-8")
        self.proc = subprocess.Popen(
            [PYTHON, "-m", "uvicorn", "web.app:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=str(ROOT),
            env=env,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )
        wait_until(self._ready, timeout=timeout, message="服务启动")
        return self

    def _ready(self):
        if self.proc.poll() is not None:
            raise RuntimeError(f"服务进程提前退出，日志见 {self.home / 'server.log'}")
        try:
            response = httpx.get(self.base_url + "/api/status", timeout=2)
            return response.status_code == 200
        except Exception:
            return False

    def stop(self, force: bool = False):
        if self.proc and self.proc.poll() is None:
            if force:
                self.proc.kill()
            else:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self._log_file:
            self._log_file.close()
            self._log_file = None

    def request(
        self,
        method: str,
        path: str,
        payload=None,
        timeout: float = 240,
        headers: dict = None,
        client_header: bool = True,
        origin: str = None,
    ):
        final_headers = dict(headers or {})
        if client_header:
            final_headers.setdefault("X-Gaojiang-Client", "acceptance")
        if origin:
            final_headers["Origin"] = origin
        response = httpx.request(
            method, self.base_url + path, json=payload, headers=final_headers, timeout=timeout
        )
        try:
            body = response.json()
        except Exception:
            body = {"raw": response.text}
        return response.status_code, body

    def get(self, path: str, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path: str, payload=None, **kwargs):
        return self.request("POST", path, payload, **kwargs)

    def status(self):
        return self.get("/api/status")[1]

    def wait_started(self, timeout: float = 20):
        wait_until(lambda: self.status().get("is_running"), timeout=timeout, message="任务启动")

    def wait_idle(self, timeout: float = 240):
        wait_until(lambda: not self.status().get("is_running"), timeout=timeout, message="任务结束")

    def wait_chapters(self, target: int, timeout: float = 240):
        def check():
            status = self.status()
            return status.get("chapters_done", 0) >= target

        return wait_until(check, timeout=timeout, message=f"生成 {target} 章")

    @property
    def log_path(self) -> Path:
        return self.home / "logs" / "gaojjiang.log"

    def log_text(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def events(self):
        """读取服务进程内的最近日志（避免依赖日志文件落盘时序）"""
        try:
            code, body = self.get("/api/diagnostics")
            return body.get("events", []) if code == 200 else []
        except Exception:
            return []

    def wait_log(self, phrase: str, timeout: float = 30):
        return wait_until(
            lambda: any(phrase in event for event in self.events()),
            timeout=timeout,
            message=f"日志出现 {phrase}",
        )


def run(main_func):
    """统一入口：打印 PASS / FAIL 并返回退出码"""
    try:
        main_func()
    except Exception as exc:
        print(f"FAIL: {exc}")
        traceback.print_exc()
        return 1
    print("PASS")
    return 0


def assert_true(condition, message: str):
    if not condition:
        raise AssertionError(message)
