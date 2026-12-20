"""生产密钥流程（python -m license.keygen）"""

import os
import stat
import subprocess
import sys
from pathlib import Path

from license.keygen import keygen

PYTHON = sys.executable
ROOT = Path(__file__).resolve().parents[1]

EXAMPLE = """# 测试模板
deepseek:
  api_key: ""
  base_url: "https://api.deepseek.com/v1"

license:
  # 验签公钥
  public_key: ""
  license_file: "./data/license.key"
"""


def _example(tmp_path: Path) -> Path:
    path = tmp_path / "config.example.yaml"
    path.write_text(EXAMPLE, encoding="utf-8")
    return path


def test_keygen_creates_keypair_and_writes_public_key(tmp_path):
    home = tmp_path / "home"
    example = _example(tmp_path)

    result = keygen(home=home, example_path=example)

    assert result["status"] == "created"
    assert len(result["public_key"]) == 64
    private_key = Path(result["private_key"])
    assert private_key.exists()
    if os.name != "nt":
        assert stat.S_IMODE(private_key.stat().st_mode) == 0o600

    # config.yaml 与模板都写入公钥
    assert result["public_key"] in (home / "config.yaml").read_text(encoding="utf-8")
    example_text = example.read_text(encoding="utf-8")
    assert result["public_key"] in example_text
    assert "# 验签公钥" in example_text, "模板注释应保留"
    # 私钥绝不写入配置或模板
    private_hex = private_key.read_text(encoding="utf-8").strip()
    assert private_hex not in example_text
    assert private_hex not in (home / "config.yaml").read_text(encoding="utf-8")


def test_keygen_reuses_existing_keypair(tmp_path):
    home = tmp_path / "home"
    example = _example(tmp_path)

    first = keygen(home=home, example_path=example)
    second = keygen(home=home, example_path=example)

    assert first["status"] == "created"
    assert second["status"] == "reused"
    assert first["public_key"] == second["public_key"]


def test_keygen_force_rotates_and_backs_up(tmp_path):
    home = tmp_path / "home"
    example = _example(tmp_path)
    first = keygen(home=home, example_path=example)

    rotated = keygen(home=home, example_path=example, force=True)

    assert rotated["status"] == "rotated"
    assert rotated["public_key"] != first["public_key"]
    assert rotated["backups"], "轮换前应备份旧私钥"
    for backup in rotated["backups"]:
        assert Path(backup).exists()
    assert rotated["public_key"] in example.read_text(encoding="utf-8")


def test_keygen_skips_example_when_disabled(tmp_path):
    home = tmp_path / "home"
    result = keygen(home=home, example_path=None)
    assert result["status"] == "created"
    assert len(result["written"]) == 1


def test_keygen_cli(tmp_path):
    home = tmp_path / "home"
    example = _example(tmp_path)
    env = os.environ.copy()
    env["GAOJIANG_HOME"] = str(home)
    result = subprocess.run(
        [PYTHON, "-m", "license.keygen", "--home", str(home), "--example", str(example)],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "私钥" in result.stdout
    assert (home / "keys" / "license_private.key").exists()
    assert "public_key" in example.read_text(encoding="utf-8")
