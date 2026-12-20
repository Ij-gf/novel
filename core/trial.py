"""整机试用账本（B-1）

- 计数落在操作系统用户数据目录，与项目无关：
  Windows: %LOCALAPPDATA%\\Gaojiang\\trial.json
  Linux/macOS: ~/.gaojang/trial.json（可用 GAOJIANG_TRIAL_DIR 覆盖，仅测试/便携场景）
- 账本缺失或损坏时按「剩余 0 章」处理（fail closed）；不自动修复、不重置。
- 已授权用户不受限，但试用计数仍然累计（授权到期后不能重新白嫖）。
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from loguru import logger

TRIAL_FILE_NAME = "trial.json"
SEEN_MARKER_NAME = ".trial_seen"


def default_trial_dir() -> Path:
    override = os.getenv("GAOJIANG_TRIAL_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "Gaojiang"
    return Path.home() / ".gaojang"


def trial_path() -> Path:
    return default_trial_dir() / TRIAL_FILE_NAME


class TrialLedger:
    """整机试用计数（缺失/损坏 = 剩余 0 章）"""

    def __init__(
        self,
        directory: Optional[Path] = None,
        max_chapters: int = 3,
        max_words: int = 10000,
    ):
        self.directory = Path(directory) if directory else default_trial_dir()
        self.path = self.directory / TRIAL_FILE_NAME
        self.marker = self.directory / SEEN_MARKER_NAME
        self.max_chapters = int(max_chapters)
        self.max_words = int(max_words)

    # ===== 读取 =====

    def load(self) -> Optional[Dict[str, Any]]:
        """返回合法账本；缺失/损坏返回 None（调用方须按剩余 0 处理）"""
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return None
            chapters = int(data.get("chapters_used", 0))
            words = int(data.get("words_used", 0))
            if chapters < 0 or words < 0:
                return None
            return {
                "version": int(data.get("version", 1)),
                "chapters_used": chapters,
                "words_used": words,
                "created_at": data.get("created_at"),
                "updated_at": data.get("updated_at"),
            }
        except (OSError, ValueError, TypeError):
            logger.warning(f"试用账本损坏，按剩余 0 章处理: {self.path}")
            return None

    def ensure_initialized(self) -> None:
        """首次运行时创建账本；若曾创建过（有 marker）但账本丢失，保持关闭状态"""
        if self.path.exists():
            return
        if self.marker.exists():
            logger.warning(f"试用账本缺失（存在首次运行标记），按剩余 0 章处理: {self.path}")
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._write({
            "version": 1,
            "chapters_used": 0,
            "words_used": 0,
            "created_at": now,
            "updated_at": now,
        })
        try:
            self.marker.write_text(now, encoding="utf-8")
        except OSError:
            pass
        logger.info(f"已初始化整机试用账本: {self.path}")

    def _write(self, data: Dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)

    # ===== 计数 =====

    def charge(self, words: int) -> bool:
        """成功落库一章后累计；账本无效时保持无效（不重建）"""
        state = self.load()
        if state is None:
            return False
        state["chapters_used"] = int(state["chapters_used"]) + 1
        state["words_used"] = int(state["words_used"]) + max(0, int(words or 0))
        state["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._write(state)
        return True

    # ===== 判定 =====

    def allows(self, next_words: int = 2500) -> Tuple[bool, str]:
        state = self.load()
        if state is None:
            return False, "TRIAL_LEDGER_INVALID"
        if int(state["chapters_used"]) >= self.max_chapters:
            return False, "TRIAL_CHAPTERS_EXHAUSTED"
        if int(state["words_used"]) + max(0, int(next_words)) > self.max_words:
            return False, "TRIAL_WORDS_EXHAUSTED"
        return True, "OK"

    def snapshot(self) -> Dict[str, Any]:
        state = self.load()
        if state is None:
            return {
                "valid": False,
                "ledger_path": str(self.path),
                "chapters_used": None,
                "words_used": None,
                "max_chapters": self.max_chapters,
                "max_words": self.max_words,
                "remaining_chapters": 0,
                "remaining_words": 0,
            }
        remaining_chapters = max(0, self.max_chapters - int(state["chapters_used"]))
        remaining_words = max(0, self.max_words - int(state["words_used"]))
        return {
            "valid": True,
            "ledger_path": str(self.path),
            "chapters_used": int(state["chapters_used"]),
            "words_used": int(state["words_used"]),
            "max_chapters": self.max_chapters,
            "max_words": self.max_words,
            "remaining_chapters": remaining_chapters,
            "remaining_words": remaining_words,
        }
