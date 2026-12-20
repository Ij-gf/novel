"""B1-R 验收：试用账本 HMAC 与发行版环境变量隔离

判定：
1. 把 trial.json 的 chapters_used 手改为 0（不更新 HMAC）→ 仍 402；
2. 破坏 HMAC / 篡改 machine 字段 → 402，`/api/status.trial.valid=false`；
3. 发行版忽略 GAOJIANG_TRIAL_DIR（即使 GAOJIANG_TEST_MODE=1），只使用系统用户目录；
4. 发行版账本同样带 HMAC（可正常初始化）。
"""

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from harness import PYTHON, ROOT, Server, assert_true, new_home, run

sys.path.insert(0, str(ROOT))
from core.license import machine_code
from license.devtools import generate_keypair


def _build(dest: Path, public_key: str):
    return subprocess.run(
        [
            PYTHON, str(ROOT / "scripts" / "build_release.py"),
            "--dest", str(dest), "--distribution", "--public-key", public_key,
        ],
        cwd=str(ROOT), capture_output=True, text=True, timeout=300,
    )


def _server_part():
    home = new_home("f14")
    server = Server(home).start()
    try:
        code, body = server.post(
            "/api/create",
            {"keywords": ["都市"], "genre": "都市", "target_words": 60000, "max_chapters": 3},
        )
        assert_true(code == 200, f"创建项目失败: {body}")
        project = body["project_id"]
        server.wait_chapters(3, timeout=180)
        server.wait_idle(timeout=180)

        ledger_path = Path(home) / "trial" / "trial.json"
        assert_true(ledger_path.exists(), f"账本应存在: {ledger_path}")
        original = json.loads(ledger_path.read_text(encoding="utf-8"))
        assert_true(original["chapters_used"] == 3, f"账本应记录 3 章: {original}")
        assert_true(len(original.get("hmac", "")) == 64, f"账本应带 HMAC: {original}")

        # 1) 手改归零但不更新 HMAC
        tampered = dict(original)
        tampered["chapters_used"] = 0
        tampered["words_used"] = 0
        ledger_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
        code, body = server.post("/api/chapter/generate", {"chapter_number": 4, "project_id": project})
        assert_true(code == 402, f"手改归零后应 402，实际 {code}: {body}")
        status = server.get("/api/status")[1]
        assert_true(status["trial"]["valid"] is False, "账本被篡改后 valid 应为 false")

        # 2) 破坏 HMAC
        broken = dict(original)
        broken["hmac"] = "0" * 64
        ledger_path.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        code, body = server.post("/api/chapter/generate", {"chapter_number": 4, "project_id": project})
        assert_true(code == 402, f"坏 HMAC 应 402，实际 {code}: {body}")

        # 3) 篡改机器绑定
        foreign = dict(original)
        foreign["machine"] = "AAAA-BBBB-CCCC-DDDD"
        ledger_path.write_text(json.dumps(foreign, ensure_ascii=False), encoding="utf-8")
        code, body = server.post("/api/chapter/generate", {"chapter_number": 4, "project_id": project})
        assert_true(code == 402, f"机器码不匹配应 402，实际 {code}: {body}")
    finally:
        server.stop()


def _distribution_part():
    tmp = Path(tempfile.mkdtemp(prefix="gaojiang_f14_"))
    _private, public = generate_keypair()
    dist_zip = tmp / "dist.zip"
    built = _build(dist_zip, public)
    assert_true(built.returncode == 0, f"发行包构建失败: {built.stderr or built.stdout}")
    dist = tmp / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist_zip) as archive:
        archive.extractall(dist)

    fake_home = tmp / "fake_home"
    fake_home.mkdir()
    override_dir = tmp / "override_trial"
    env = os.environ.copy()
    env.update({
        "HOME": str(fake_home),
        "GAOJIANG_HOME": str(dist),
        "GAOJIANG_TEST_MODE": "1",
        "GAOJIANG_TRIAL_DIR": str(override_dir),
    })
    result = subprocess.run(
        [
            PYTHON, "-c",
            "import json;"
            "from core.trial import default_trial_dir, TrialLedger;"
            "d=default_trial_dir();"
            "l=TrialLedger();"
            "l.ensure_initialized();"
            "s=l.snapshot();"
            "print(json.dumps({'dir':str(d),'valid':s['valid'],"
            "'machine':s['machine'],'remaining':s['remaining_chapters']}))",
        ],
        cwd=str(dist), env=env, capture_output=True, text=True, timeout=120,
    )
    assert_true(result.returncode == 0, f"发行版账本初始化失败: {result.stderr}")
    assert_true('"valid": true' in result.stdout, f"发行版账本应可初始化: {result.stdout}")
    assert_true('"remaining": 3' in result.stdout, f"发行版首次应剩余 3 章: {result.stdout}")
    assert_true(str(override_dir) not in result.stdout,
                f"发行版不应使用 GAOJIANG_TRIAL_DIR: {result.stdout}")
    assert_true(str(fake_home) in result.stdout,
                f"发行版应使用系统用户目录（HOME）: {result.stdout}")
    assert_true(machine_code() in result.stdout, "发行版账本应绑定本机机器码")


def main():
    _server_part()
    _distribution_part()


if __name__ == "__main__":
    raise SystemExit(run(main))
