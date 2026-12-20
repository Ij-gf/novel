"""顺序执行全部验收脚本，任何一个失败即返回非 0

用法：python scripts/run_acceptance.py
"""

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = [
    "f1_config_wizard.py",
    "f2_trial_gate.py",
    "f3_license.py",
    "f4_resume.py",
    "f5_rewrite.py",
    "f6_draft.py",
    "f7_export.py",
    "f8_ledger.py",
    "f9_startup.py",
    "f10_trial_ledger.py",
    "f11_distribution.py",
    "f12_security.py",
    "f13_distribution_public_key.py",
    "f14_trial_hmac.py",
    "f15_machine_binding.py",
    "f16_clean_install.py",
]


def main() -> int:
    failures = []
    for name in SCRIPTS:
        path = ROOT / "scripts" / "acceptance" / name
        started = time.time()
        print(f"\n===== {name} =====", flush=True)
        result = subprocess.run([sys.executable, str(path)], cwd=str(ROOT))
        cost = time.time() - started
        if result.returncode != 0:
            failures.append(name)
            print(f"----- {name} FAILED (exit {result.returncode}, {cost:.1f}s) -----")
        else:
            print(f"----- {name} OK ({cost:.1f}s) -----")

    print("\n===== 验收汇总 =====")
    print(f"通过 {len(SCRIPTS) - len(failures)}/{len(SCRIPTS)}")
    if failures:
        print("失败项: " + ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
