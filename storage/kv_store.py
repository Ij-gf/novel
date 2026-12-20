"""KV存储模块（基于SQLite）"""

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger


class KVStore:
    """键值存储（SQLite）"""

    def __init__(self, db_path: str = "./data/kv_store.db"):
        """初始化KV存储"""
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_tables()

        logger.debug(f"KV存储初始化完成: {self.db_path}")

    def _init_tables(self):
        """初始化数据表"""
        cursor = self.conn.cursor()

        # 通用KV表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS kv_table (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 章节表（version 用于单章改写留痕）
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chapters (
                chapter_number INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                word_count INTEGER NOT NULL,
                plan_json TEXT NOT NULL,
                verification_json TEXT,
                version INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 角色状态表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS character_states (
                character_name TEXT PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 伏笔表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS foreshadowing (
                id TEXT PRIMARY KEY,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                plant_chapter INTEGER,
                resolve_chapter INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 老库迁移：补 version / updated_at 列
        existing = {row["name"] for row in cursor.execute("PRAGMA table_info(chapters)")}
        if "version" not in existing:
            cursor.execute("ALTER TABLE chapters ADD COLUMN version INTEGER DEFAULT 1")
        if "updated_at" not in existing:
            cursor.execute("ALTER TABLE chapters ADD COLUMN updated_at TIMESTAMP")

        self.conn.commit()

    # ===== 通用KV操作 =====

    def set(self, key: str, value: Any):
        """设置键值"""
        cursor = self.conn.cursor()
        value_json = json.dumps(value, ensure_ascii=False)
        cursor.execute("""
            INSERT OR REPLACE INTO kv_table (key, value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
        """, (key, value_json))
        self.conn.commit()

    def get(self, key: str, default: Any = None) -> Any:
        """获取值"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT value FROM kv_table WHERE key = ?", (key,))
        row = cursor.fetchone()
        if row:
            return json.loads(row["value"])
        return default

    def delete(self, key: str):
        """删除键"""
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM kv_table WHERE key = ?", (key,))
        self.conn.commit()

    # ===== 章节操作 =====

    def save_chapter(self, chapter_data: Dict[str, Any]) -> int:
        """保存章节，返回保存后的版本号（已存在则 +1）"""
        cursor = self.conn.cursor()
        plan = chapter_data.get("plan", {})
        chapter_number = plan.get("chapter_number")
        cursor.execute("SELECT version FROM chapters WHERE chapter_number = ?", (chapter_number,))
        row = cursor.fetchone()
        version = (int(row["version"] or 1) + 1) if row else 1
        cursor.execute("""
            INSERT OR REPLACE INTO chapters
            (chapter_number, title, content, word_count, plan_json, verification_json,
             version, created_at, updated_at)
            VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                COALESCE((SELECT created_at FROM chapters WHERE chapter_number = ?), CURRENT_TIMESTAMP),
                CURRENT_TIMESTAMP
            )
        """, (
            chapter_number,
            plan.get("title"),
            chapter_data.get("content"),
            chapter_data.get("word_count"),
            json.dumps(plan, ensure_ascii=False),
            json.dumps(chapter_data.get("verification_result"), ensure_ascii=False),
            version,
            chapter_number,
        ))
        self.conn.commit()
        logger.debug(f"保存章节: {chapter_number} (v{version})")
        return version

    def get_chapter(self, chapter_number: int) -> Optional[Dict[str, Any]]:
        """获取章节"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM chapters WHERE chapter_number = ?", (chapter_number,))
        row = cursor.fetchone()
        if row:
            return {
                "plan": json.loads(row["plan_json"]),
                "content": row["content"],
                "word_count": row["word_count"],
                "version": int(row["version"] or 1),
                "updated_at": row["updated_at"],
                "verification_result": json.loads(row["verification_json"])
                if row["verification_json"]
                else None,
            }
        return None

    def get_recent_chapters(self, n: int = 3) -> List[Dict[str, Any]]:
        """获取最近n章"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT * FROM chapters
            ORDER BY chapter_number DESC
            LIMIT ?
        """, (n,))
        rows = cursor.fetchall()

        chapters = []
        for row in reversed(rows):
            chapters.append({
                "plan": json.loads(row["plan_json"]),
                "content": row["content"],
                "word_count": row["word_count"],
                "version": int(row["version"] or 1),
                "summary": row["content"][:200] + "..." if len(row["content"]) > 200 else row["content"],
            })
        return chapters

    def get_all_chapters(self) -> List[Dict[str, Any]]:
        """获取所有章节"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM chapters ORDER BY chapter_number")
        rows = cursor.fetchall()

        chapters = []
        for row in rows:
            chapters.append({
                "plan": json.loads(row["plan_json"]),
                "content": row["content"],
                "word_count": row["word_count"],
                "version": int(row["version"] or 1),
                "verification_result": json.loads(row["verification_json"])
                if row["verification_json"]
                else None,
            })
        return chapters

    def count_chapters(self) -> int:
        cursor = self.conn.cursor()
        cursor.execute("SELECT COUNT(*) AS c FROM chapters")
        return int(cursor.fetchone()["c"])

    def total_words(self) -> int:
        cursor = self.conn.cursor()
        cursor.execute("SELECT COALESCE(SUM(word_count), 0) AS w FROM chapters")
        return int(cursor.fetchone()["w"])

    # ===== 任务状态（断点续跑） =====

    def save_job_state(self, state: Dict[str, Any]):
        self.set("job_state", state)

    def get_job_state(self) -> Dict[str, Any]:
        return self.get("job_state", {}) or {}

    # ===== 失败章节记录（F6 留稿） =====

    def record_failure(self, chapter_number: int, failed_dimensions: List[str], draft_path: str = ""):
        failures = self.get("failed_chapters", []) or []
        failures = [f for f in failures if int(f.get("chapter_number", -1)) != int(chapter_number)]
        failures.append({
            "chapter_number": int(chapter_number),
            "failed_dimensions": failed_dimensions,
            "draft_path": draft_path,
        })
        self.set("failed_chapters", failures)

    def get_failures(self) -> List[Dict[str, Any]]:
        return self.get("failed_chapters", []) or []

    def clear_failure(self, chapter_number: int):
        """章节后来补生成成功时，从失败清单里移除"""
        failures = self.get("failed_chapters", []) or []
        remaining = [
            item for item in failures if int(item.get("chapter_number", -1)) != int(chapter_number)
        ]
        if len(remaining) != len(failures):
            self.set("failed_chapters", remaining)

    # ===== 角色状态操作 =====

    def update_character_state(self, character_name: str, state: Dict[str, Any]):
        """更新角色状态"""
        cursor = self.conn.cursor()
        state_json = json.dumps(state, ensure_ascii=False)
        cursor.execute("""
            INSERT OR REPLACE INTO character_states (character_name, state_json, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
        """, (character_name, state_json))
        self.conn.commit()

    def get_character_state(self, character_name: str) -> Optional[Dict[str, Any]]:
        """获取角色状态"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT state_json FROM character_states WHERE character_name = ?", (character_name,))
        row = cursor.fetchone()
        if row:
            return json.loads(row["state_json"])
        return None

    def get_all_character_states(self) -> Dict[str, Dict[str, Any]]:
        """获取所有角色状态"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT character_name, state_json FROM character_states")
        rows = cursor.fetchall()
        return {row["character_name"]: json.loads(row["state_json"]) for row in rows}

    # ===== 伏笔操作 =====

    def add_foreshadowing(self, foreshadow_id: str, description: str, plant_chapter: int):
        """添加伏笔"""
        cursor = self.conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO foreshadowing (id, description, status, plant_chapter)
            VALUES (?, ?, 'planted', ?)
        """, (foreshadow_id, description, plant_chapter))
        self.conn.commit()

    def resolve_foreshadowing(self, foreshadow_id: str, resolve_chapter: int):
        """回收伏笔"""
        cursor = self.conn.cursor()
        cursor.execute("""
            UPDATE foreshadowing
            SET status = 'resolved', resolve_chapter = ?
            WHERE id = ?
        """, (resolve_chapter, foreshadow_id))
        self.conn.commit()

    def get_pending_foreshadowing(self) -> List[Dict[str, Any]]:
        """获取待回收伏笔"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT * FROM foreshadowing
            WHERE status = 'planted'
            ORDER BY plant_chapter
        """)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    def get_all_foreshadowing(self) -> List[Dict[str, Any]]:
        """获取所有伏笔"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM foreshadowing ORDER BY plant_chapter")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]

    # ===== 摘要操作 =====

    def get_volume_summary(self, volume_id: str) -> str:
        """获取卷摘要"""
        return self.get(f"volume_summary_{volume_id}", "")

    def update_volume_summary(self, volume_id: str, summary: str):
        """更新卷摘要"""
        self.set(f"volume_summary_{volume_id}", summary)

    def get_book_summary(self) -> str:
        """获取全书摘要"""
        return self.get("book_summary", "")

    def update_book_summary(self, summary: str):
        """更新全书摘要"""
        self.set("book_summary", summary)

    def close(self):
        """关闭连接"""
        self.conn.close()
