"""N1 验收：发行版忽略机器码环境变量，一码不能多机

判定：
1. 发行版设置 GAOJIANG_MACHINE_ID 后，machine_code() 与真实指纹一致（环境变量无效）；
2. 用伪造指纹签发的授权，在伪造环境下激活必须失败（MACHINE_MISMATCH），而不是 BAD_SIGNATURE；
3. 两个隔离 HOME 环境分别尝试激活同一授权，均失败，不会写入 license.key。
"""

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, assert_true, run

sys.path.insert(0, str(ROOT))
from core.license import build_payload, machine_code, verify_token
from license.devtools import generate_keypair, sign_payload

FORGED_RAW = "FORGED-MACHINE-N1"


def _build(dest: Path, public_key: str):
    return subprocess.run(
        [
            PYTHON, str(ROOT / "scripts" / "build_release.py"),
            "--dest", str(dest), "--distribution", "--public-key", public_key,
        ],
        cwd=str(ROOT), capture_output=True, text=True, timeout=300,
    )


def _python_in(dist: Path, home: Path, code: str):
    env = os.environ.copy()
    env.update({
        "HOME": str(home),
        "GAOJIANG_HOME": str(dist),
        "GAOJIANG_MACHINE_ID": FORGED_RAW,
        "GAOJIANG_TEST_MODE": "1",
        "GAOJIANG_MOCK": "1",
    })
    return subprocess.run(
        [PYTHON, "-c", code], cwd=str(dist), env=env, capture_output=True, text=True, timeout=120
    )


def main():
    tmp = Path(tempfile.mkdtemp(prefix="gaojiang_f15_"))
    test_private, test_public = generate_keypair()

    real_code = machine_code()

    os.environ["GAOJIANG_TEST_MODE"] = "1"
    os.environ["GAOJIANG_MACHINE_ID"] = FORGED_RAW
    forged_code = machine_code()
    os.environ.pop("GAOJIANG_MACHINE_ID", None)
    os.environ.pop("GAOJIANG_TEST_MODE", None)
    assert_true(forged_code != real_code, f"开发测试模式下伪造指纹应生效: {forged_code} vs {real_code}")

    forged_token = sign_payload(
        build_payload(forged_code, "standard", "forged", amount=0,
                      plan="standard", order="ORD-N1-FORGED"),
        test_private,
    )
    control = verify_token(forged_token, test_public, forged_code)
    assert_true(control.valid is True, "前置条件：伪造机器授权在开发环境应有效")

    dist_zip = tmp / "dist.zip"
    built = _build(dist_zip, test_public)
    assert_true(built.returncode == 0, f"发行包构建失败: {built.stderr or built.stdout}")
    dist = tmp / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist_zip) as archive:
        archive.extractall(dist)

    code = (
        "import json, os;"
        "from core.config import Config;"
        "from core.license import LicenseManager, machine_code;"
        "m=LicenseManager(%r, Config('config.yaml'));"
        "act=m.activate(%r);"
        "print(json.dumps({'machine':machine_code(),'activated':act.valid,"
        "'reason':act.reason,'source':m.public_key_source(),"
        "'license_file_exists':os.path.exists(m.license_path)}))"
        % (str(dist), forged_token)
    )

    results = []
    for index in (1, 2):
        home = tmp / f"home{index}"
        home.mkdir()
        result = _python_in(dist, home, code)
        assert_true(result.returncode == 0, f"环境{index}执行失败: {result.stderr}")
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        results.append(payload)
        assert_true(payload["machine"] == real_code,
                    f"环境{index}应忽略 GAOJIANG_MACHINE_ID，实际 {payload['machine']}")
        assert_true(payload["activated"] is False, f"环境{index}伪造授权不应激活成功")
        assert_true(payload["reason"] == "MACHINE_MISMATCH",
                    f"环境{index}应因机器不匹配失败，实际 {payload['reason']}")
        assert_true(payload["license_file_exists"] is False, f"环境{index}不应写入 license.key")
        assert_true(payload["source"] == "build_info.FROZEN_PUBLIC_KEY", "发行版应使用冻结公钥")

    assert_true(len({item["machine"] for item in results}) == 1, "两个隔离环境的机器码应一致")


if __name__ == "__main__":
    raise SystemExit(run(main))
