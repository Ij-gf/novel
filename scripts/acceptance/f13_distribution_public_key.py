"""S1-R 验收：发行包公钥不可篡改、无自签能力

判定：
1. 发行包不含 license/devtools.py，`core.license` 不再暴露 sign_payload / generate_keypair；
2. 把发行包内可写的 config.yaml 公钥替换为攻击者公钥后，用攻击者私钥签发的授权仍激活失败；
3. 发行版验签公钥来源必须是 build_info.FROZEN_PUBLIC_KEY（完全忽略 config.yaml）。
"""

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, assert_true, run

sys.path.insert(0, str(ROOT))
from core.license import build_payload, machine_code
from license.devtools import generate_keypair, sign_payload


def _build(dest: Path, public_key: str):
    return subprocess.run(
        [
            PYTHON, str(ROOT / "scripts" / "build_release.py"),
            "--dest", str(dest), "--distribution", "--public-key", public_key,
        ],
        cwd=str(ROOT), capture_output=True, text=True, timeout=300,
    )


def _python_in(dist: Path, code: str, extra_env=None):
    env = os.environ.copy()
    env["GAOJIANG_HOME"] = str(dist)
    env.update(extra_env or {})
    return subprocess.run(
        [PYTHON, "-c", code], cwd=str(dist), env=env, capture_output=True, text=True, timeout=120
    )


def main():
    tmp = Path(tempfile.mkdtemp(prefix="gaojiang_f13_"))
    dist_zip = tmp / "dist.zip"
    test_private, test_public = generate_keypair()
    attacker_private, attacker_public = generate_keypair()
    assert_true(test_public != attacker_public, "两把测试公钥不应相同")

    built = _build(dist_zip, test_public)
    assert_true(built.returncode == 0, f"发行包构建失败: {built.stderr or built.stdout}")

    dist = tmp / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist_zip) as archive:
        names = set(archive.namelist())
        assert_true("license/devtools.py" not in names, "发行包不得包含 license/devtools.py")
        archive.extractall(dist)

    # 攻击者改写可写配置里的公钥
    (dist / "config.yaml").write_text(
        "license:\n"
        f'  public_key: "{attacker_public}"\n'
        "  license_file: \"./data/license.key\"\n"
        "mock:\n"
        "  enabled: true\n",
        encoding="utf-8",
    )
    attacker_token = sign_payload(
        build_payload(machine_code(), "standard", "attacker", amount=0,
                      plan="standard", order="ORD-ATTACK"),
        attacker_private,
    )

    result = _python_in(
        dist,
        "import json;"
        "from core.config import Config;"
        "from core.license import LicenseManager;"
        "from core.build_info import DISTRIBUTION, FROZEN_PUBLIC_KEY;"
        "c=Config('config.yaml');"
        "m=LicenseManager(%r, c);"
        "act=m.activate(%r);"
        "print(json.dumps({'activated':act.valid,'reason':act.reason,"
        "'source':m.public_key_source(),'public_key':m.public_key(),"
        "'config_key':c.license_public_key,'frozen':FROZEN_PUBLIC_KEY,"
        "'distribution':DISTRIBUTION}))"
        % (str(dist), attacker_token),
    )
    assert_true(result.returncode == 0, f"发行包内执行失败: {result.stderr}")
    assert_true('"activated": false' in result.stdout,
                f"篡改 config.yaml 公钥后不应激活成功: {result.stdout}")
    assert_true('"reason": "BAD_SIGNATURE"' in result.stdout,
                f"应以冻结公钥验签失败: {result.stdout}")
    assert_true('"source": "build_info.FROZEN_PUBLIC_KEY"' in result.stdout,
                f"发行版必须只认冻结公钥: {result.stdout}")
    assert_true(f'"public_key": "{test_public}"' in result.stdout, "验签公钥应保持构建期公钥")
    assert_true(f'"config_key": "{attacker_public}"' in result.stdout, "前置条件：config 已被改写")

    # core.license 不再含签名函数
    no_sign = _python_in(
        dist,
        "import core.license as m;"
        "assert not hasattr(m,'sign_payload');"
        "assert not hasattr(m,'generate_keypair');"
        "assert not hasattr(m,'ensure_dev_keypair')",
    )
    assert_true(no_sign.returncode == 0, f"core.license 不应保留签名能力: {no_sign.stderr}")

    # 控制组：测试私钥签发的同机器授权仍可激活
    good_token = sign_payload(
        build_payload(machine_code(), "standard", "testkey", amount=0,
                      plan="standard", order="ORD-CONTROL"),
        test_private,
    )
    good = _python_in(
        dist,
        "import json;"
        "from core.config import Config;"
        "from core.license import LicenseManager;"
        "m=LicenseManager(%r, Config('config.yaml'));"
        "act=m.activate(%r);"
        "print(json.dumps({'activated':act.valid,'reason':act.reason}))"
        % (str(dist), good_token),
    )
    assert_true(good.returncode == 0, f"控制组执行失败: {good.stderr}")
    assert_true('"activated": true' in good.stdout, f"合法授权应可激活: {good.stdout}")


if __name__ == "__main__":
    raise SystemExit(run(main))
