"""F3 验收：离线授权（Ed25519 + 机器码绑定）

判定：
1. python -m license.issue --machine <ID> 产出可用授权串（退出码 0）；
2. 篡改 1 字节后校验返回 False；
3. 换机返回 MACHINE_MISMATCH；
4. 同一机器码重复发码幂等（台账不重复写）。
"""

import csv
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, assert_true, new_home, run

sys.path.insert(0, str(ROOT))
from core.license import LicenseManager, machine_code, verify_token


def _cli(home: Path, args):
    env = os.environ.copy()
    env["GAOJIANG_HOME"] = str(home)
    return subprocess.run(
        [PYTHON, "-m", "license.issue", *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _token(stdout: str) -> str:
    for line in stdout.splitlines():
        if line.startswith("LICENSE:"):
            return line.split("LICENSE:", 1)[1].strip()
    raise AssertionError(f"输出中未找到 LICENSE: {stdout}")


def main():
    home = new_home("f3")
    machine = "AAAA-BBBB-CCCC-1111"

    result = _cli(home, ["--machine", machine, "--buyer", "验收买家", "--amount", "149"])
    assert_true(result.returncode == 0, f"发码失败: {result.stderr}{result.stdout}")
    token = _token(result.stdout)

    manager = LicenseManager(home)
    public_key = manager.public_key()
    assert_true(bool(public_key), "应存在验签公钥")

    info = verify_token(token, public_key, machine)
    assert_true(info.valid and info.reason == "OK", f"授权应校验通过: {info.to_dict()}")
    assert_true(info.edition == "standard", f"版本应为 standard: {info.edition}")

    # 篡改 1 字节
    payload_part = token.split(".")[1]
    index = max(0, len(payload_part) // 2)
    flipped = "A" if payload_part[index] != "A" else "B"
    tampered = token[: 4 + index] + flipped + token[4 + index + 1 :]
    tampered_info = verify_token(tampered, public_key, machine)
    assert_true(tampered_info.valid is False, "篡改后的授权必须校验失败")

    # 换机
    other = verify_token(token, public_key, "9999-8888-7777-6666")
    assert_true(other.valid is False and other.reason == "MACHINE_MISMATCH",
                f"换机应返回 MACHINE_MISMATCH，实际 {other.reason}")

    # 幂等
    again = _cli(home, ["--machine", machine, "--buyer", "验收买家", "--amount", "149"])
    assert_true(again.returncode == 0, f"重复发码失败: {again.stderr}")
    assert_true(_token(again.stdout) == token, "同一机器码应复用原授权串")
    assert_true("幂等" in again.stdout, f"应提示幂等: {again.stdout}")

    ledger_path = home / "data" / "licenses" / "orders.csv"
    rows = list(csv.DictReader(ledger_path.read_text(encoding="utf-8").splitlines()))
    assert_true(len(rows) == 1, f"台账不应重复写入，实际 {len(rows)} 行")

    # 本机机器码发码也应可用
    local = _cli(home, ["--machine", machine_code()])
    assert_true(local.returncode == 0, f"本机发码失败: {local.stderr}")

    # --verify 缺 --machine 必须给出明确错误（退出码非 0）
    missing_machine = _cli(home, ["--verify", token])
    assert_true(missing_machine.returncode != 0, "缺少 --machine 时应失败")
    assert_true("--machine" in (missing_machine.stderr + missing_machine.stdout),
                f"应提示需要 --machine: {missing_machine.stderr}")


if __name__ == "__main__":
    raise SystemExit(run(main))
