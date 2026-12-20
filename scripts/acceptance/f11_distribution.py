"""S-1 验收：发行包与发码端物理分离

判定：
1. 发行包内不存在 license/keygen.py、license/issue.py、scripts/build_release.py；
2. 发行包无法自签：`python -m license.keygen/issue` 与 `license.devtools` 均不可用；
3. config.example.yaml 与内建默认配置都含非空公钥；
4. 用临时测试私钥（不在包内）签发的授权，能在发行包内验签通过；
5. 构建时公钥为空必须失败。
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


def _build(dest: Path, public_key: str = ""):
    cmd = [PYTHON, str(ROOT / "scripts" / "build_release.py"), "--dest", str(dest), "--distribution"]
    if public_key:
        cmd += ["--public-key", public_key]
    return subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=300)


def _python_in(dist: Path, code: str):
    env = os.environ.copy()
    env["GAOJIANG_HOME"] = str(dist)
    return subprocess.run(
        [PYTHON, "-c", code], cwd=str(dist), env=env, capture_output=True, text=True, timeout=120
    )


def main():
    tmp = Path(tempfile.mkdtemp(prefix="gaojiang_dist_"))
    dist_zip = tmp / "gaojiang-dist-testkey.zip"
    private_hex, public_hex = generate_keypair()

    # 1) 公钥为空 -> 构建失败
    failed = _build(tmp / "should-fail.zip")
    assert_true(failed.returncode != 0, f"公钥为空时构建应失败: {failed.stdout}{failed.stderr}")

    # 2) 带测试公钥构建
    built = _build(dist_zip, public_hex)
    assert_true(built.returncode == 0, f"发行包构建失败: {built.stderr or built.stdout}")

    with zipfile.ZipFile(dist_zip) as archive:
        names = set(archive.namelist())
        for forbidden in ("license/keygen.py", "license/issue.py", "license/devtools.py",
                          "scripts/build_release.py", "scripts/run_acceptance.py"):
            assert_true(forbidden not in names, f"发行包不得包含 {forbidden}")
        assert_true(not any(n.startswith("tests/") for n in names), "发行包不得包含 tests/")
        assert_true(not any(n.startswith("scripts/acceptance/") for n in names),
                    "发行包不得包含 scripts/acceptance/")
        example = archive.read("config.example.yaml").decode("utf-8")
        builtin = archive.read("core/config.py").decode("utf-8")
        build_info = archive.read("core/build_info.py").decode("utf-8")
        assert_true(public_hex in example, "config.example.yaml 应内置公钥")
        assert_true(public_hex in builtin, "内建默认配置应内置公钥")
        assert_true("DISTRIBUTION = True" in build_info, "build_info 应标记发行版")
        assert_true(public_hex in build_info, "build_info 应冻结公钥")
        for name in names:
            if name.startswith(("keys/", "data/", "output/", "logs/")) or name == "config.yaml":
                raise AssertionError(f"发行包不得包含 {name}")

    dist = tmp / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist_zip) as archive:
        archive.extractall(dist)

    # 私钥不得出现在发行包任何文件中
    for path in dist.rglob("*"):
        if path.is_file():
            assert_true(private_hex not in path.read_text(encoding="utf-8", errors="ignore"),
                        f"私钥泄露到发行包: {path}")

    # 3) 无签名能力
    keygen = _python_in(dist, "import runpy; runpy.run_module('license.keygen', run_name='__main__')")
    assert_true(keygen.returncode != 0, "发行包内不应能运行 license.keygen")
    issue = _python_in(dist, "import runpy; runpy.run_module('license.issue', run_name='__main__')")
    assert_true(issue.returncode != 0, "发行包内不应能运行 license.issue")
    devtools = _python_in(dist, "import license.devtools")
    assert_true(devtools.returncode != 0, "发行包内不得存在 license/devtools.py")
    no_sign = _python_in(dist, "import core.license as m; assert not hasattr(m,'sign_payload'); assert not hasattr(m,'generate_keypair')")
    assert_true(no_sign.returncode == 0, f"core.license 不应再含签名函数: {no_sign.stderr}")

    # 4) 测试私钥签发的授权可在发行包内验签
    token = sign_payload(
        build_payload(machine_code(), "standard", "testkey", amount=0,
                      plan="standard", order="ORD-DIST-TEST"),
        private_hex,
    )
    verify = _python_in(
        dist,
        "import json;"
        "from core.config import Config;"
        "from core.license import verify_token, machine_code, LicenseManager;"
        "from core.build_info import DISTRIBUTION;"
        "c=Config('config.yaml');"
        "m=LicenseManager(%r, c);"
        "info=verify_token(%r, m.public_key(), machine_code());"
        "act=m.activate(%r);"
        "print(json.dumps({'valid':info.valid,'plan':info.to_dict()['plan'],"
        "'order':info.to_dict()['order'],'licensed':act.valid,"
        "'distribution':DISTRIBUTION,'source':m.public_key_source()}))"
        % (str(dist), token, token),
    )
    assert_true(verify.returncode == 0, f"发行包内验签执行失败: {verify.stderr}")
    assert_true('"valid": true' in verify.stdout, f"发行包内应验签通过: {verify.stdout}")
    assert_true('"licensed": true' in verify.stdout, f"发行包内应能激活授权: {verify.stdout}")
    assert_true('"plan": "standard"' in verify.stdout, "载荷应包含 plan")
    assert_true('"order": "ORD-DIST-TEST"' in verify.stdout, "载荷应包含 order")
    assert_true('"source": "build_info.FROZEN_PUBLIC_KEY"' in verify.stdout,
                "发行版必须只认冻结公钥")


if __name__ == "__main__":
    raise SystemExit(run(main))
