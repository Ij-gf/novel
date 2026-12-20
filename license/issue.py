"""发码脚本：python -m license.issue"""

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
    sign_payload,
    verify_token,
)


def _home(value: str = "") -> Path:
    if value:
        return Path(value).expanduser()
    env_home = os.getenv("GAOJIANG_HOME")
    return Path(env_home).expanduser() if env_home else ROOT_DIR


def _ledger(home: Path) -> LicenseLedger:
    return LicenseLedger(home / "data" / "licenses" / "orders.csv")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="稿匠 · 离线授权发码工具")
    parser.add_argument("--machine", default="", help="目标机器码（默认本机）")
    parser.add_argument("--buyer", default="未登记", help="买家标识（昵称/订单备注）")
    parser.add_argument("--amount", type=float, default=149.0, help="成交金额（仅记账）")
    parser.add_argument("--order-id", default="", help="订单号（默认按机器码自动生成）")
    parser.add_argument("--edition", default="standard", choices=list(EDITIONS.keys()), help="授权版本")
    parser.add_argument("--expires-at", default=None, help="到期时间 ISO8601（默认永久）")
    parser.add_argument("--out", default="", help="把授权码另存为文件")
    parser.add_argument("--init-key", action="store_true", help="生成/打印 Ed25519 密钥对")
    parser.add_argument("--verify", default="", help="校验一段授权码")
    parser.add_argument("--list", action="store_true", help="打印发码台账")
    parser.add_argument("--home", default="", help="运行目录（默认 GAOJIANG_HOME 或仓库根）")
    args = parser.parse_args(argv)

    home = _home(args.home)
    manager = LicenseManager(home)
    ledger = _ledger(home)

    if args.init_key:
        private_hex, public_hex = manager.ensure_dev_keypair()
        print(f"私钥文件（仅本机，勿分发）: {manager.private_key_path}")
        print(f"公钥文件（可内置到客户端）: {manager.public_key_path}")
        print(f"PUBLIC_KEY: {public_hex}")
        return 0

    if args.list:
        rows = ledger.rows()
        print(f"台账文件: {ledger.path}")
        print(f"记录数: {len(rows)}  金额合计: {ledger.summary()['amount_total']}")
        for row in rows:
            print(
                f"- {row['issued_at']} | {row['order_id']} | {row['buyer']} | "
                f"{row['machine_code']} | {row['edition']} | ¥{row['amount']}"
            )
        return 0

    if args.verify:
        info = verify_token(args.verify, manager.public_key(), args.machine or machine_code())
        print(json.dumps(info.to_dict(), ensure_ascii=False, indent=2))
        return 0 if info.valid else 1

    private_hex, public_hex = manager.ensure_dev_keypair()
    target_machine = (args.machine or machine_code()).strip()

    existing = ledger.find_by_machine(target_machine)
    if existing:
        print("该机器码已发过授权（幂等：不重复写台账）")
        print(f"订单号: {existing['order_id']}")
        print(f"买家: {existing['buyer']}  金额: ¥{existing['amount']}")
        print(f"LICENSE: {existing['license_token']}")
        return 0

    order_id = args.order_id or f"ORD-{target_machine.replace('-', '')[:12]}"
    payload = build_payload(
        machine=target_machine,
        edition=args.edition,
        buyer=args.buyer,
        amount=args.amount,
        expires_at=args.expires_at,
    )
    payload["order_id"] = order_id
    token = sign_payload(payload, private_hex)

    ledger.append({
        "order_id": order_id,
        "buyer": args.buyer,
        "machine_code": target_machine,
        "license_token": token,
        "edition": args.edition,
        "amount": f"{args.amount:.2f}",
    })

    if args.out:
        Path(args.out).expanduser().write_text(token, encoding="utf-8")

    print(f"发码成功（{EDITIONS[args.edition]['name']}）")
    print(f"机器码: {target_machine}")
    print(f"订单号: {order_id}")
    print(f"台账: {ledger.path}")
    print(f"LICENSE: {token}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
