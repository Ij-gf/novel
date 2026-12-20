"""S-2 验收：只绑定本机 + 写操作自定义头 + Origin/CORS 收紧"""

import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import Server, assert_true, new_home, run


def _connectable(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


def main():
    home = new_home("f12")
    server = Server(home).start()
    try:
        local_origin = f"http://127.0.0.1:{server.port}"

        # 1) 无自定义头的写操作 -> 403
        code, body = server.post("/api/config", {"mock": True}, client_header=False)
        assert_true(code == 403, f"无自定义头应 403，实际 {code}: {body}")
        assert_true(body.get("code") == "MISSING_CLIENT_HEADER", f"错误码不符: {body}")

        # 2) 伪造 Origin 的写操作 -> 403
        code, body = server.post(
            "/api/config", {"mock": True}, origin="http://evil.example.com"
        )
        assert_true(code == 403, f"伪造 Origin 应 403，实际 {code}: {body}")
        assert_true(body.get("code") == "FORBIDDEN_ORIGIN", f"错误码不符: {body}")

        # 3) 本机同端口 Origin + 自定义头 -> 放行，且 CORS 只回本机来源
        code, body = server.post("/api/config", {"mock": True}, origin=local_origin)
        assert_true(code == 200, f"本机来源应放行，实际 {code}: {body}")

        # 4) 只读请求无需自定义头
        code, body = server.get("/api/status", client_header=False)
        assert_true(code == 200, f"GET 应放行，实际 {code}")

        # 5) 本机但端口不匹配的 Origin -> 403
        code, body = server.get(
            "/api/status", origin="http://127.0.0.1:9", client_header=False
        )
        assert_true(code == 403, f"端口不匹配的 Origin 应 403，实际 {code}")

        # 6) 预检：本机放行、伪造拒绝
        import httpx

        good = httpx.options(
            server.base_url + "/api/config",
            headers={"Origin": local_origin, "Access-Control-Request-Method": "POST"},
            timeout=5,
        )
        assert_true(good.status_code == 204, f"本机预检应 204，实际 {good.status_code}")
        assert_true(
            good.headers.get("access-control-allow-origin") == local_origin,
            f"CORS 应只允许本机来源: {dict(good.headers)}",
        )
        bad = httpx.options(
            server.base_url + "/api/config",
            headers={"Origin": "http://evil.example.com", "Access-Control-Request-Method": "POST"},
            timeout=5,
        )
        assert_true(bad.status_code == 403, f"伪造来源预检应 403，实际 {bad.status_code}")
        assert_true("access-control-allow-origin" not in bad.headers, "伪造来源不得回 CORS 允许头")

        # 7) 服务只绑定 127.0.0.1：非回环地址不可连接
        non_loopback = socket.gethostbyname(socket.gethostname())
        if not non_loopback.startswith("127."):
            assert_true(
                not _connectable(non_loopback, server.port),
                f"服务不应监听非回环地址 {non_loopback}:{server.port}",
            )

        # 8) favicon 不再 404
        icon = httpx.get(server.base_url + "/favicon.ico", timeout=5)
        assert_true(icon.status_code == 200, f"favicon 不应 404，实际 {icon.status_code}")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
