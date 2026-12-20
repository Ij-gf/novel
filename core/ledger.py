"""发码台账（F8）

本地 CSV 台账，记录订单号 / 买家 / 机器码 / 授权码 / 金额 / 时间。
同一机器码重复发码为幂等：返回已有记录，不重复追加。
"""

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

CSV_COLUMNS = [
    "order_id",
    "buyer",
    "machine_code",
    "license_token",
    "edition",
    "amount",
    "issued_at",
]


class LicenseLedger:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _ensure(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with open(self.path, "w", encoding="utf-8", newline="") as f:
                csv.DictWriter(f, fieldnames=CSV_COLUMNS).writeheader()

    def rows(self) -> List[Dict[str, str]]:
        if not self.path.exists():
            return []
        with open(self.path, "r", encoding="utf-8", newline="") as f:
            return [dict(row) for row in csv.DictReader(f)]

    def find_by_machine(self, machine: str) -> Optional[Dict[str, str]]:
        for row in self.rows():
            if row.get("machine_code") == machine:
                return row
        return None

    def append(self, row: Dict[str, Any]) -> Dict[str, str]:
        """幂等写入：同机器码已存在则直接返回旧记录"""
        machine = str(row.get("machine_code", ""))
        existing = self.find_by_machine(machine)
        if existing:
            return existing
        self._ensure()
        record = {key: str(row.get(key, "")) for key in CSV_COLUMNS}
        record.setdefault("issued_at", "")
        if not record["issued_at"]:
            record["issued_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(self.path, "a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writerow(record)
        return record

    def summary(self) -> Dict[str, Any]:
        rows = self.rows()
        total = 0.0
        for row in rows:
            try:
                total += float(row.get("amount") or 0)
            except ValueError:
                continue
        return {"count": len(rows), "amount_total": round(total, 2)}
