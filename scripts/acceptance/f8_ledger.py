"""F8 验收：发码台账

判定：
1. orders.csv 含订单号/买家/机器码/授权码/金额/时间；
2. 同一机器码重复发码幂等；
3. /api/ledger 可查看台账且不回显完整授权码。
"""

import csv
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, Server, assert_true, new_home, run

REQUIRED_COLUMNS = {
    "order",
    "plan",
    "buyer",
    "machine_code",
    "license_token",
    "edition",
    "amount",
    "issued_at",
}


def _cli(home: Path, machine: str):
    env = os.environ.copy()
    env["GAOJIANG_HOME"] = str(home)
    return subprocess.run(
        [
            PYTHON, "-m", "license.issue",
            "--machine", machine,
            "--plan", "standard",
            "--order", f"ORD-{machine[:4]}",
            "--buyer", "台账验收",
            "--amount", "149",
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def main():
    home = new_home("f8")
    machine_a = "AAAA-1111-BBBB-2222"
    machine_b = "CCCC-3333-DDDD-4444"

    assert_true(_cli(home, machine_a).returncode == 0, "机器 A 发码失败")
    assert_true(_cli(home, machine_b).returncode == 0, "机器 B 发码失败")
    assert_true(_cli(home, machine_a).returncode == 0, "机器 A 重复发码失败")

    ledger_path = home / "data" / "licenses" / "orders.csv"
    assert_true(ledger_path.exists(), "台账文件不存在")
    with open(ledger_path, "r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert_true(len(rows) == 2, f"台账应为 2 条（幂等），实际 {len(rows)}")
    assert_true(REQUIRED_COLUMNS.issubset(set(rows[0].keys())), f"台账列缺失: {rows[0].keys()}")
    assert_true(all(row["amount"] == "149.00" for row in rows), "金额应记录")
    assert_true(all(row["plan"] == "standard" and row["edition"] == "standard" for row in rows),
                "plan 应写入台账")
    assert_true(all(row["order"].startswith("ORD-") for row in rows), "订单号应写入台账")
    assert_true(all(row["license_token"].startswith("GJ1.") for row in rows), "应记录完整授权码")
    assert_true(all(row["issued_at"] for row in rows), "应记录发码时间")

    server = Server(home).start()
    try:
        code, body = server.get("/api/ledger")
        assert_true(code == 200, f"台账接口失败: {body}")
        assert_true(body["summary"]["count"] == 2, f"接口台账条数不符: {body['summary']}")
        assert_true(len(body["orders"]) == 2, "接口应返回 2 条订单")
        for order in body["orders"]:
            assert_true("license_token" not in order, "接口不得回显完整授权码")
    finally:
        server.stop()


if __name__ == "__main__":
    raise SystemExit(run(main))
