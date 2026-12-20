"""项目管理（F4 断点续跑的基础）

每个项目一个目录：<home>/data/projects/<project_id>/
- kv_store.db   SQLite：world_setting / characters / book_plan / chapters / job_state
- vector_db/    向量记忆
- meta.json     供 /api/projects 快速读取的摘要

输出目录固定为 <output_base>/<project_id>/，让「续跑」「单章改写后重导出」
「失败章留稿」都落在同一个可预期的目录里。
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger

from storage.kv_store import KVStore
from storage.vector_db import VectorDB


class ProjectManager:
    def __init__(self, home: Path, output_base: Path):
        self.home = Path(home)
        self.root = self.home / "data" / "projects"
        self.root.mkdir(parents=True, exist_ok=True)
        self.output_base = Path(output_base)
        self._kv_cache: Dict[str, KVStore] = {}
        self._vector_cache: Dict[str, VectorDB] = {}

    # ===== 路径 =====

    def project_dir(self, project_id: str) -> Path:
        return self.root / project_id

    def output_dir(self, project_id: str) -> Path:
        path = self.output_base / project_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def exists(self, project_id: str) -> bool:
        if not project_id:
            return False
        directory = self.project_dir(project_id)
        return (directory / "kv_store.db").exists() or (directory / "meta.json").exists()

    # ===== 创建 =====

    def create(self, keywords: List[str], genre: str, target_words: int) -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        project_id = f"p{stamp}_{uuid.uuid4().hex[:4]}"
        (self.project_dir(project_id)).mkdir(parents=True, exist_ok=True)
        self.save_meta(
            project_id,
            id=project_id,
            keywords=keywords,
            genre=genre,
            target_words=target_words,
            title="未命名",
            status="created",
            chapters_done=0,
            chapters_total=0,
            words_done=0,
            created_at=datetime.now().isoformat(timespec="seconds"),
            updated_at=datetime.now().isoformat(timespec="seconds"),
        )
        logger.info(f"创建项目 {project_id}")
        return project_id

    # ===== 资源 =====

    def kv(self, project_id: str) -> KVStore:
        if project_id not in self._kv_cache:
            db_path = self.project_dir(project_id) / "kv_store.db"
            self._kv_cache[project_id] = KVStore(str(db_path))
        return self._kv_cache[project_id]

    def vector(self, project_id: str) -> VectorDB:
        if project_id not in self._vector_cache:
            path = self.project_dir(project_id) / "vector_db"
            self._vector_cache[project_id] = VectorDB(str(path))
        return self._vector_cache[project_id]

    def close(self, project_id: str):
        kv = self._kv_cache.pop(project_id, None)
        if kv is not None:
            try:
                kv.close()
            except Exception:
                pass
        self._vector_cache.pop(project_id, None)

    # ===== meta =====

    def meta_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "meta.json"

    def read_meta(self, project_id: str) -> Dict[str, Any]:
        try:
            return json.loads(self.meta_path(project_id).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def save_meta(self, project_id: str, **fields) -> Dict[str, Any]:
        meta = self.read_meta(project_id)
        meta.update(fields)
        meta.setdefault("id", project_id)
        meta["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.project_dir(project_id).mkdir(parents=True, exist_ok=True)
        self.meta_path(project_id).write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return meta

    # ===== 查询 =====

    def list(self) -> List[Dict[str, Any]]:
        projects = []
        if not self.root.exists():
            return projects
        for path in self.root.iterdir():
            if not path.is_dir():
                continue
            meta = self.read_meta(path.name)
            if not meta:
                continue
            projects.append(self.summary(path.name, meta))
        projects.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return projects

    def summary(self, project_id: str, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        meta = meta or self.read_meta(project_id)
        if self.exists(project_id):
            kv = self.kv(project_id)
            chapters = kv.get_all_chapters()
            meta = dict(meta)
            meta["chapters_done"] = len(chapters)
            meta["words_done"] = sum(ch.get("word_count") or 0 for ch in chapters)
            book_plan = kv.get("book_plan") or {}
            meta["chapters_total"] = sum(len(v.get("chapters", [])) for v in book_plan.get("volumes", []))
            state = kv.get_job_state() or {}
            if state.get("status"):
                meta["status"] = state["status"]
            meta["failed_chapters"] = state.get("failed_chapters", [])
            meta["current_chapter"] = state.get("current_chapter", 0)
        meta.setdefault("chapters_done", 0)
        meta.setdefault("chapters_total", 0)
        meta.setdefault("words_done", 0)
        meta.setdefault("status", "created")
        meta["id"] = project_id
        meta["path"] = str(self.project_dir(project_id))
        meta["output_dir"] = str(self.output_base / project_id)
        return meta

    def latest(self) -> Optional[str]:
        projects = self.list()
        return projects[0]["id"] if projects else None
