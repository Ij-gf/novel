"""发码脚本（发码 SOP 对齐）

用法：
    python -m license.keygen                                   # 首次：生成并写入公钥
    python -m license.issue --machine <ID> --plan standard --order <订单号> --out license.txt
    python -m license.issue --machine <ID> --verify <授权码>   # 校验必须给机器码
    python -m license.issue --list                             # 查看台账

注意：本模块是「发码人」工具，不随用户发行包分发；客户端只需要公钥。
"""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.ledger import LicenseLedger
from core.license import (
    EDITIONS,
    LicenseManager,
    build_payload,
    machine_code,
    verify_token,
)
from license.devtools import ensure_dev_keypair, sign_payload


def _home(value: str = "") -> Path:
    if value:
        return Path(value).expanduser()
    env_home = os.getenv("GAOJIANG_HOME")
    return Path(env_home).expanduser() if env_home else ROOT_DIR


def _ledger(home: Path) -> LicenseLedger:
    return LicenseLedger(home / "data" / "licenses" / "orders.csv")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="稿匠 · 离线授权发码工具")
    parser.add_argument("--machine", default="", help="目标机器码（发码默认本机；--verify 必填）")
    parser.add_argument("--plan", default="standard", choices=list(EDITIONS.keys()), help="套餐")
    parser.add_argument("--order", default="", help="订单号（默认按机器码生成，写入载荷与台账）")
    parser.add_argument("--out", default="", help="把授权码写入指定文件")
    parser.add_argument("--buyer", default="未登记", help="买家标识（昵称/备注）")
    parser.add_argument("--amount", type=float, default=149.0, help="成交金额（仅记账）")
    parser.add_argument("--expires-at", default=None, help="到期时间 ISO8601（默认永久）")
    parser.add_argument("--init-key", action="store_true", help="（兼容旧用法）生成密钥对，等价于 license.keygen")
    parser.add_argument("--verify", default="", help="校验一段授权码（必须同时给 --machine）")
    parser.add_argument("--list", action="store_true", help="打印发码台账")
    parser.add_argument("--home", default="", help="运行目录（默认 GAOJIANG_HOME 或仓库根）")
    args = parser.parse_args(argv)

    home = _home(args.home)
    manager = LicenseManager(home)
    ledger = _ledger(home)

    if args.init_key:
        private_hex, public_hex = ensure_dev_keypair(manager)
        print(f"私钥文件（仅本机，勿分发）: {manager.private_key_path}")
        print(f"公钥文件（可内置到客户端）: {manager.public_key_path}")
        print(f"PUBLIC_KEY: {public_hex}")
        print("提示：推荐改用 python -m license.keygen（会同步写入 config.yaml 与模板）")
        return 0

    if args.list:
        rows = ledger.rows()
        print(f"台账文件: {ledger.path}")
        print(f"记录数: {len(rows)}  金额合计: {ledger.summary()['amount_total']}")
        for row in rows:
            print(
                f"- {row['issued_at']} | 订单 {row['order']} | 套餐 {row['plan']} | "
                f"{row['buyer']} | {row['machine_code']} | ¥{row['amount']}"
            )
        return 0

    if args.verify:
        if not args.machine:
            print("错误：--verify 必须同时提供 --machine <机器码>，否则无法校验机器绑定", file=sys.stderr)
            return 2
        info = verify_token(args.verify, manager.public_key(), args.machine)
        print(json.dumps(info.to_dict(), ensure_ascii=False, indent=2))
        return 0 if info.valid else 1

    private_hex, _public_hex = ensure_dev_keypair(manager)
    target_machine = (args.machine or machine_code()).strip()

    existing = ledger.find_by_machine(target_machine)
    if existing:
        print("该机器码已发过授权（幂等：不重复写台账）")
        print(f"订单: {existing['order']}  套餐: {existing['plan']}  金额: ¥{existing['amount']}")
        if existing["plan"] != args.plan:
            print(f"注意：已有套餐为 {existing['plan']}，本次请求 {args.plan}；如需升级请人工处理")
        print(f"LICENSE: {existing['license_token']}")
        return 0

    order = args.order or f"ORD-{target_machine.replace('-', '')[:12]}"
    payload = build_payload(
        machine=target_machine,
        edition=args.plan,
        plan=args.plan,
        order=order,
        buyer=args.buyer,
        amount=args.amount,
        expires_at=args.expires_at,
    )
    token = sign_payload(payload, private_hex)

    ledger.append({
        "order": order,
        "plan": args.plan,
        "buyer": args.buyer,
        "machine_code": target_machine,
        "license_token": token,
        "edition": args.plan,
        "amount": f"{args.amount:.2f}",
    })

    if args.out:
        Path(args.out).expanduser().write_text(token, encoding="utf-8")

    print(f"发码成功（{EDITIONS[args.plan]['name']}）")
    print(f"机器码: {target_machine}")
    print(f"订单: {order}")
    print(f"台账: {ledger.path}")
    print(f"LICENSE: {token}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
