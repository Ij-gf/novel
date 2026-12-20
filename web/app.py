"""稿匠 · AI 小说创作工作台 —— 本地 Web 服务（FastAPI）

相对原版新增的能力（对应方案 F1–F8）：
- F1 配置向导：/api/config（GET 状态 / POST 保存并测试连通）
- F2 免费 3 章闸门：超出试用额度返回 402 {"code": "TRIAL_LIMIT"}
- F3 离线授权：/api/license（Ed25519 签名 + 机器码绑定）
- F4 断点续跑：/api/projects、/api/resume（按已落库章节续跑）
- F5 单章改写：/api/chapter/rewrite
- F6 失败章留稿：drafts/chapter_XXX.draft.txt，并 skip-and-continue
- F7 合规导出：OutputAgent 写显式标识 + metadata.json(AIGC)
- F8 发码台账：/api/ledger（只读查看 core/ledger.py 的 orders.csv）
"""

import asyncio
import sys
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pydantic import BaseModel
from starlette.datastructures import MutableHeaders

ROOT_DIR = Path(__file__).parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agents.character_agent import CharacterAgent
from agents.coordinator import CoordinatorAgent
from agents.generation_agent import GenerationAgent
from agents.memory_agent import MemoryAgent
from agents.output_agent import OutputAgent
from agents.plan_agent import PlanAgent
from agents.verification_agent import VerificationAgent
from agents.world_agent import WorldAgent
from core.ledger import LicenseLedger
from core.license import LicenseManager
from core.llm_factory import build_llm, is_mock_mode
from core.project import ProjectManager
from core.settings import APP_VERSION, SettingsManager, runtime_home
from core.trial import TrialLedger

STATIC_DIR = Path(__file__).parent / "static"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CLIENT_HEADER = "x-gaojiang-client"


# ===== 请求模型 =====


class NovelTask(BaseModel):
    keywords: List[str] = []
    genre: str = "都市"
    target_words: int = 300000
    project_id: Optional[str] = None
    max_chapters: Optional[int] = None


class ResumeTask(BaseModel):
    project_id: Optional[str] = None
    max_chapters: Optional[int] = None


class ConfigPayload(BaseModel):
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    pro_model: Optional[str] = None
    flash_model: Optional[str] = None
    output_dir: Optional[str] = None
    mock: Optional[bool] = None


class LicensePayload(BaseModel):
    license: str


class ChapterPayload(BaseModel):
    chapter_number: int
    project_id: Optional[str] = None


class RewritePayload(BaseModel):
    chapter_number: int
    instruction: str = ""
    project_id: Optional[str] = None


class ExportPayload(BaseModel):
    project_id: Optional[str] = None


# ===== 异常 / 响应 =====


class TrialLimitError(Exception):
    def __init__(self, message: str, trial: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.trial = trial or {}

    def response(self) -> JSONResponse:
        return JSONResponse(
            status_code=402,
            content={
                "code": "TRIAL_LIMIT",
                "message": self.message,
                "trial": self.trial,
                "upgrade": "购买授权后可在同一台机器继续创作（详见落地页 / 购买说明）",
            },
        )


class ConnectionManager:
    """WebSocket连接管理"""

    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                self.disconnect(connection)


# ===== 服务 =====


class NovelWebCreator:
    """Web 版创作服务：管理配置 / 授权 / 项目 / 生成任务"""

    def __init__(self, home: Optional[Path] = None):
        self.home = Path(home) if home else runtime_home()
        self.events: deque = deque(maxlen=500)
        self.settings = SettingsManager(self.home)
        self._bind_config()
        self.is_running = False
        self.current_stage = ""
        self.progress = 0
        self.current_project: Optional[str] = None
        self.last_error: Optional[str] = None
        self._task: Optional[asyncio.Task] = None
        self._setup_logging()

    def _bind_config(self):
        self.config = self.settings.config
        self.license = LicenseManager(self.home, self.config)
        self.projects = ProjectManager(self.home, self.config.output_dir)
        self.ledger = LicenseLedger(self.home / "data" / "licenses" / "orders.csv")
        self.trial = TrialLedger(
            max_chapters=self.config.trial_max_chapters,
            max_words=self.config.trial_max_words,
        )
        self.trial.ensure_initialized()
        self.mock = is_mock_mode(self.config)

    # ===== 整机试用闸门（所有入口统一走这里） =====

    def _trial_allows(self, next_words: Optional[int] = None):
        if self.license.status()["licensed"]:
            return True, "OK"
        return self.trial.allows(
            next_words if next_words is not None else self.config.chapter_length
        )

    def _trial_snapshot(self) -> Dict[str, Any]:
        snapshot = self.trial.snapshot()
        snapshot["licensed"] = self.license.status()["licensed"]
        return snapshot

    def _charge_trial(self, words: int) -> None:
        """章节成功落库后累计整机用量（授权用户也累计，避免退授权后重置）"""
        if not self.trial.charge(words):
            logger.warning("试用账本无效，本章用量未记账（账本保持关闭）")

    def _trial_limit_error(self, reason: str) -> "TrialLimitError":
        snapshot = self._trial_snapshot()
        if reason == "TRIAL_LEDGER_INVALID":
            message = snapshot.get("message") or "试用账本不可用，已按剩余 0 章处理；请激活授权后继续"
        else:
            message = "本机免费试用额度已用完（3 章 / 1 万字），请购买授权后继续"
        return TrialLimitError(message, snapshot)

    def _setup_logging(self):
        logger.remove()
        logger.add(sys.stderr, level=self.config.log_level)
        log_file = self.config.log_file
        log_file.parent.mkdir(parents=True, exist_ok=True)
        logger.add(str(log_file), rotation="10 MB", encoding="utf-8", level=self.config.log_level)
        # 内存环形缓冲：供 /api/diagnostics 自助诊断（也便于验收脚本核验关键日志）
        logger.add(
            lambda message: self.events.append(str(message).rstrip()),
            level="INFO",
            format="{time:HH:mm:ss} | {level} | {message}",
        )

    def reload_config(self):
        self.settings.reload()
        self._bind_config()
        self._setup_logging()
        logger.info(f"配置已重新加载，模式: {'离线 mock' if self.mock else 'DeepSeek'}")

    # ===== 状态 =====

    def status(self) -> Dict[str, Any]:
        project_summary = None
        project_id = self.current_project or self.projects.latest()
        if project_id and self.projects.exists(project_id):
            project_summary = self.projects.summary(project_id)
        elif project_id:
            project_summary = self.projects.read_meta(project_id) or None
        return {
            "ok": True,
            "version": APP_VERSION,
            "is_running": self.is_running,
            "stage": self.current_stage,
            "progress": self.progress,
            "configured": self.config.is_configured,
            "mode": "mock" if self.mock else "live",
            "config": self.settings.status(),
            "license": self.license.status(),
            "trial": self._trial_snapshot(),
            "project": project_summary,
            "chapters_done": (project_summary or {}).get("chapters_done", 0),
            "chapters_total": (project_summary or {}).get("chapters_total", 0),
            "words_done": (project_summary or {}).get("words_done", 0),
            "error": self.last_error,
        }

    def _resolve_project(self, project_id: Optional[str]) -> str:
        if project_id and self.projects.exists(project_id):
            return project_id
        latest = self.projects.latest()
        if latest:
            return latest
        raise ValueError("还没有任何项目，请先创建")

    # ===== Agent 组装 =====

    def _build_agents(self, project_id: str) -> Dict[str, Any]:
        kv = self.projects.kv(project_id)
        vector = self.projects.vector(project_id)
        llm_pro = build_llm(self.config, self.config.pro_model)
        llm_flash = build_llm(self.config, self.config.flash_model)
        output_dir = self.projects.output_dir(project_id)
        return {
            "kv": kv,
            "vector": vector,
            "coordinator": CoordinatorAgent(llm_pro, kv),
            "world": WorldAgent(llm_pro, kv),
            "character": CharacterAgent(llm_pro, kv),
            "plan": PlanAgent(llm_pro, kv),
            "generation": GenerationAgent(llm_flash, kv),
            "verification": VerificationAgent(llm_pro, kv),
            "memory": MemoryAgent(llm_pro, kv, vector),
            "output": OutputAgent(llm_flash, kv, str(output_dir)),
        }

    # ===== 进度广播 =====

    async def _emit(self, stage: str, progress: int, message: str, data: Optional[dict] = None):
        self.current_stage = stage
        self.progress = progress
        await ws_manager.broadcast({
            "type": "progress",
            "stage": stage,
            "progress": progress,
            "message": message,
            "data": data or {},
        })

    async def _agent_status(self, agent: str, status: str):
        await ws_manager.broadcast({"type": "agent_status", "agent": agent, "status": status})

    # ===== 初始化阶段（世界观 / 角色 / 大纲） =====

    async def _run_setup(self, agents: Dict[str, Any], project_id: str, keywords, genre, target_words):
        kv = agents["kv"]
        kv.set("novel_config", {
            "project_id": project_id,
            "keywords": keywords,
            "genre": genre,
            "target_words": target_words,
        })

        await self._emit("init", 5, "初始化小说...")
        await agents["coordinator"].execute({
            "action": "initialize_novel",
            "keywords": keywords,
            "genre": genre,
            "target_words": target_words,
        })

        await self._emit("world", 15, "生成世界观...", {"agent": "world"})
        await self._agent_status("world", "active")
        world_result = await agents["world"].execute({
            "action": "generate_world",
            "keywords": keywords,
            "genre": genre,
        })
        await self._agent_status("world", "completed")
        if world_result["status"] != "success":
            raise RuntimeError(f"世界观生成失败: {world_result.get('error')}")
        world = world_result["world"]
        self.projects.save_meta(project_id, title=world.get("title") or "未命名")
        await self._emit("world", 25, f"世界观完成: {world.get('title')}", {
            "title": world.get("title"),
            "era": world.get("era"),
        })

        await self._emit("character", 30, "生成角色...", {"agent": "character"})
        await self._agent_status("character", "active")
        character_result = await agents["character"].execute({"action": "generate_characters"})
        await self._agent_status("character", "completed")
        if character_result["status"] != "success":
            raise RuntimeError(f"角色生成失败: {character_result.get('error')}")
        protagonist = character_result["characters"].get("protagonist", {})
        await self._emit("character", 40, f"角色完成: {protagonist.get('name')}", {
            "protagonist": protagonist.get("name"),
            "character_count": len(character_result["characters"].get("supporting", [])) + 2,
        })

        await self._emit("plan", 45, "生成全书规划...", {"agent": "plan"})
        await self._agent_status("plan", "active")
        plan_result = await agents["plan"].execute({
            "action": "generate_plan",
            "target_words": target_words,
        })
        await self._agent_status("plan", "completed")
        if plan_result["status"] != "success":
            raise RuntimeError(f"全书规划失败: {plan_result.get('error')}")

        book_plan = plan_result["book_plan"]
        total_chapters = sum(len(v["chapters"]) for v in book_plan["volumes"])
        self.projects.save_meta(project_id, chapters_total=total_chapters)
        await self._emit("plan", 50, f"规划完成: {len(book_plan['volumes'])}卷 {total_chapters}章", {
            "volumes": len(book_plan["volumes"]),
            "chapters": total_chapters,
        })
        return book_plan

    # ===== 单章生产（生成 → 10 维校验 → 失败留稿） =====

    async def _produce_chapter(
        self,
        agents: Dict[str, Any],
        chapter_plan: Dict[str, Any],
        emit_progress=None,
    ):
        kv = agents["kv"]
        chapter_num = int(chapter_plan["chapter_number"])
        max_retries = max(1, int(self.config.max_retries))
        feedback = ""
        last_chapter = None
        last_failed: List[str] = []

        for attempt in range(max_retries):
            try:
                context_result = await agents["memory"].execute({
                    "action": "retrieve_context",
                    "chapter_plan": chapter_plan,
                })
                if attempt > 0 and feedback:
                    gen_result = await agents["generation"].execute({
                        "action": "regenerate_chapter",
                        "chapter_number": chapter_num,
                        "feedback": feedback,
                    })
                else:
                    gen_result = await agents["generation"].execute({
                        "action": "generate_chapter",
                        "chapter_plan": chapter_plan,
                        "context": context_result.get("context", {}),
                    })

                if gen_result.get("status") != "success":
                    last_failed = ["生成失败"]
                    logger.warning(f"第{chapter_num}章生成失败（{attempt + 1}/{max_retries}）: {gen_result.get('error')}")
                    continue

                chapter = gen_result["chapter"]
                last_chapter = chapter

                verify_result = await agents["verification"].execute({
                    "action": "verify_chapter",
                    "chapter": chapter,
                })
                if verify_result.get("passed"):
                    await agents["memory"].execute({"action": "update_memory", "chapter": chapter})
                    logger.info(f"✓ 第{chapter_num}章通过 10 维校验并落库")
                    return True, chapter

                last_failed = verify_result.get("failed_dimensions", [])
                feedback = self._build_feedback(verify_result)
                logger.warning(f"第{chapter_num}章校验失败（{attempt + 1}/{max_retries}）: {last_failed}")

                serious_dims = ["字数检查", "时间线一致性", "角色状态一致性", "设定约束"]
                if any(dim in serious_dims for dim in last_failed):
                    revise = await agents["plan"].execute({
                        "action": "revise_chapter_plan",
                        "chapter_number": chapter_num,
                        "failed_dimensions": last_failed,
                    })
                    if revise.get("status") == "success" and revise.get("revised_chapter"):
                        chapter_plan.update(revise["revised_chapter"])
            except Exception as exc:
                last_failed = [f"异常: {exc}"]
                logger.error(f"第{chapter_num}章处理异常（{attempt + 1}/{max_retries}）: {exc}")

        # F6：失败章保留为草稿，并继续后续章节
        draft_path = None
        if last_chapter is not None:
            draft_path = agents["output"].write_draft(
                last_chapter,
                last_failed,
                reason=f"重试 {max_retries} 次仍未通过 10 维校验",
            )
        kv.record_failure(chapter_num, last_failed, str(draft_path or ""))
        logger.warning(
            f"chapter {chapter_num} failed after {max_retries} attempts -> draft saved, skip-and-continue"
        )
        return False, last_chapter

    def _build_feedback(self, verify_result: Dict[str, Any]) -> str:
        parts = []
        for detail in verify_result.get("details", []):
            if detail.get("passed", True):
                continue
            issues = detail.get("issues") or []
            if issues:
                parts.append(f"【{detail.get('name', '')}】问题: {'; '.join(issues)}")
            suggestion = detail.get("fix_suggestion")
            if suggestion:
                parts.append(f"建议: {suggestion}")
        return "\n".join(parts) if parts else "请改进章节质量"

    # ===== 主流程（支持断点续跑） =====

    async def run_pipeline(
        self,
        project_id: str,
        resume: bool = False,
        max_chapters: Optional[int] = None,
    ):
        self.is_running = True
        self.current_project = project_id
        self.last_error = None
        kv = self.projects.kv(project_id)

        try:
            # 入口闸门：额度已用尽/账本损坏时不执行任何生成（含世界观/大纲）
            allowed, reason = self._trial_allows()
            if not allowed:
                trial_state = self._trial_snapshot()
                message = (
                    "本机免费试用额度已用完（3 章 / 1 万字），请购买授权后继续"
                    if trial_state.get("valid")
                    else (trial_state.get("message") or "试用账本不可用，已按剩余 0 章处理，请激活授权后继续")
                )
                logger.warning(f"trial limit reached before setup: {message}")
                await ws_manager.broadcast({
                    "type": "trial_limit",
                    "code": "TRIAL_LIMIT",
                    "message": message,
                    "trial": trial_state,
                })
                kv.save_job_state({"status": "trial_limit", "failed_chapters": [], "updated_at": _now()})
                self.projects.save_meta(project_id, status="trial_limit")
                return {
                    "status": "trial_limit",
                    "chapters": kv.count_chapters(),
                    "words": kv.total_words(),
                    "failed_chapters": [],
                    "output_dir": str(self.projects.output_dir(project_id)),
                }

            agents = self._build_agents(project_id)
            meta = self.projects.read_meta(project_id)
            keywords = meta.get("keywords") or self.config.keywords
            genre = meta.get("genre") or self.config.genre
            target_words = int(meta.get("target_words") or self.config.target_words)

            book_plan = kv.get("book_plan")
            setup_done = bool(book_plan and kv.get("world_setting") and kv.get("characters"))

            if not setup_done:
                if resume:
                    logger.warning("续跑时缺少世界观/角色/大纲，重新执行初始化阶段")
                book_plan = await self._run_setup(agents, project_id, keywords, genre, target_words)
                kv.set("novel_config", {
                    "project_id": project_id,
                    "keywords": keywords,
                    "genre": genre,
                    "target_words": target_words,
                })
            else:
                kv.set("novel_config", {
                    "project_id": project_id,
                    "keywords": keywords,
                    "genre": genre,
                    "target_words": target_words,
                })
                logger.info(f"复用已有设定与大纲，进入章节阶段（resume={resume}）")

            all_chapters: List[Dict[str, Any]] = []
            for volume in book_plan.get("volumes", []):
                all_chapters.extend(volume.get("chapters", []))
            total = len(all_chapters)
            done_numbers = {int(ch["plan"]["chapter_number"]) for ch in kv.get_all_chapters()}
            pending = [cp for cp in all_chapters if int(cp["chapter_number"]) not in done_numbers]

            if resume and pending:
                logger.info(f"resume from chapter {int(pending[0]['chapter_number'])}")
                await self._emit("generate", 50, f"从第{int(pending[0]['chapter_number'])}章继续", {
                    "resume_from": int(pending[0]["chapter_number"]),
                    "chapters_done": len(done_numbers),
                    "chapters_total": total,
                })

            await self._agent_status("generation", "active")
            produced = 0
            trial_hit = False
            for chapter_plan in pending:
                chapter_num = int(chapter_plan["chapter_number"])

                if max_chapters is not None and produced >= max_chapters:
                    logger.info(f"本次已生成 {produced} 章，达到 max_chapters={max_chapters}，暂停")
                    break

                allowed, reason = self._trial_allows()
                if not allowed:
                    trial_hit = True
                    trial_state = self._trial_snapshot()
                    message = (
                        "本机免费试用额度已用完（3 章 / 1 万字），请购买授权后继续"
                        if trial_state.get("valid")
                        else (trial_state.get("message") or "试用账本不可用，已按剩余 0 章处理，请激活授权后继续")
                    )
                    logger.warning(f"trial limit reached: {message}")
                    await ws_manager.broadcast({
                        "type": "trial_limit",
                        "code": "TRIAL_LIMIT",
                        "message": message,
                        "trial": trial_state,
                    })
                    break

                progress = 50 + int((len(done_numbers) / max(total, 1)) * 40)
                await self._emit(
                    "generate",
                    min(progress, 90),
                    f"生成第{chapter_num}章 ({len(done_numbers) + 1}/{total})",
                    {"chapter_num": chapter_num, "total": total, "current": len(done_numbers) + 1},
                )
                ok, chapter = await self._produce_chapter(agents, chapter_plan)
                produced += 1
                if ok:
                    done_numbers.add(chapter_num)
                    kv.clear_failure(chapter_num)
                    self._charge_trial(int((chapter or {}).get("word_count") or 0))
                self.projects.save_meta(
                    project_id,
                    status="running",
                    chapters_done=kv.count_chapters(),
                    words_done=kv.total_words(),
                    current_chapter=chapter_num,
                )
            await self._agent_status("generation", "completed")

            # 全局一致性校验（与既有流程一致）
            if kv.count_chapters() > 0:
                await self._emit("verify_global", 92, "全局一致性校验...")
                await self._agent_status("verification", "active")
                try:
                    await agents["verification"].execute({"action": "verify_global"})
                except Exception as exc:
                    logger.warning(f"全局校验跳过: {exc}")
                await self._agent_status("verification", "completed")

            # 导出（含合规标识）
            export_result = {"status": "skipped", "output_dir": str(self.projects.output_dir(project_id))}
            if kv.count_chapters() > 0:
                await self._emit("export", 95, "导出小说（含 AI 生成标识）...", {"agent": "output"})
                await self._agent_status("output", "active")
                export_result = await agents["output"].execute({"action": "export_novel"})
                await self._agent_status("output", "completed")

            failures = kv.get_failures()
            done_now = kv.count_chapters()
            attempted = done_now + len(failures)
            if trial_hit:
                status = "trial_limit"
                message = "本机免费试用额度已用完（3 章 / 1 万字），已导出试读章节"
            elif attempted < total:
                status = "paused"
                message = f"本次已生成 {done_now}/{total} 章，未达计划章数，可继续创作"
            elif failures:
                status = "completed_with_drafts"
                message = f"计划章节已全部处理，{len(failures)} 章未通过校验，已保留草稿"
            else:
                status = "completed"
                message = "小说创作完成!"

            kv.save_job_state({
                "status": status,
                "current_chapter": kv.count_chapters(),
                "failed_chapters": [item["chapter_number"] for item in failures],
                "updated_at": _now(),
            })
            self.projects.save_meta(
                project_id,
                status=status,
                chapters_done=kv.count_chapters(),
                words_done=kv.total_words(),
                chapters_total=total,
            )

            chapters = kv.get_all_chapters()
            await ws_manager.broadcast({
                "type": "complete",
                "stage": status,
                "progress": 100,
                "message": message,
                "chapters": len(chapters),
                "words": sum(ch["word_count"] for ch in chapters),
                "success_rate": 100 if not failures else int(len(chapters) / max(len(chapters) + len(failures), 1) * 100),
                "failed_chapters": [item["chapter_number"] for item in failures],
                "trial_limit": trial_hit,
                "output_dir": export_result.get("output_dir", ""),
            })
            self.progress = 100
            self.current_stage = status
            return {
                "status": status,
                "chapters": len(chapters),
                "words": sum(ch["word_count"] for ch in chapters),
                "failed_chapters": [item["chapter_number"] for item in failures],
                "output_dir": export_result.get("output_dir", ""),
            }

        except Exception as exc:
            self.last_error = str(exc)
            logger.error(f"创作失败: {exc}")
            kv.save_job_state({"status": "failed", "error": str(exc)})
            self.projects.save_meta(project_id, status="failed")
            await ws_manager.broadcast({"type": "error", "message": str(exc)})
            raise
        finally:
            self.is_running = False

    async def start_novel(self, task: NovelTask) -> Dict[str, Any]:
        """HTTP /api/create：启动新项目或继续指定项目"""
        if self.is_running:
            return {"status": "error", "code": "BUSY", "message": "已有任务在运行"}

        if task.project_id:
            if not self.projects.exists(task.project_id):
                return {"status": "error", "code": "NOT_FOUND", "message": "项目不存在"}
            project_id = task.project_id
        else:
            project_id = self.projects.create(
                keywords=task.keywords or self.config.keywords,
                genre=task.genre or self.config.genre,
                target_words=task.target_words or self.config.target_words,
            )

        kv = self.projects.kv(project_id)
        allowed, reason = self._trial_allows()
        if not allowed:
            raise self._trial_limit_error(reason)

        self._task = asyncio.create_task(
            self.run_pipeline(project_id, resume=bool(task.project_id), max_chapters=task.max_chapters)
        )
        return {"status": "success", "message": "任务已启动", "project_id": project_id}

    async def resume(self, project_id: Optional[str], max_chapters: Optional[int] = None) -> Dict[str, Any]:
        if self.is_running:
            return {"status": "error", "code": "BUSY", "message": "已有任务在运行"}
        pid = self._resolve_project(project_id)
        allowed, reason = self._trial_allows()
        if not allowed:
            raise self._trial_limit_error(reason)
        self._task = asyncio.create_task(self.run_pipeline(pid, resume=True, max_chapters=max_chapters))
        return {"status": "success", "project_id": pid, "message": "已从断点继续"}

    async def generate_single_chapter(self, project_id: Optional[str], chapter_number: int) -> Dict[str, Any]:
        """按章生成（试用闸门的 HTTP 判定点）"""
        if self.is_running:
            return {"status": "error", "code": "BUSY", "message": "已有任务在运行"}
        pid = self._resolve_project(project_id)
        kv = self.projects.kv(pid)

        existing = kv.get_chapter(chapter_number)
        if existing:
            return {
                "status": "exists",
                "chapter_number": chapter_number,
                "version": existing.get("version", 1),
                "word_count": existing.get("word_count"),
                "message": "该章已存在",
            }

        # 试用闸门先于大纲查找：额度用尽时统一返回 402
        allowed, reason = self._trial_allows()
        if not allowed:
            raise self._trial_limit_error(reason)

        book_plan = kv.get("book_plan") or {}
        chapter_plan = None
        for volume in book_plan.get("volumes", []):
            for chapter in volume.get("chapters", []):
                if int(chapter.get("chapter_number", -1)) == int(chapter_number):
                    chapter_plan = chapter
                    break
        if chapter_plan is None:
            return {"status": "error", "code": "NO_PLAN", "message": "该项目还没有第 %s 章大纲，请先运行创作" % chapter_number}

        agents = self._build_agents(pid)
        self.is_running = True
        try:
            ok, chapter = await self._produce_chapter(agents, chapter_plan)
        finally:
            self.is_running = False
        saved = kv.get_chapter(chapter_number)
        if not ok or saved is None:
            return {
                "status": "draft",
                "chapter_number": chapter_number,
                "message": "该章未通过 10 维校验，已保留草稿",
                "draft": str(self.projects.output_dir(pid) / "drafts" / f"chapter_{chapter_number:03d}.draft.txt"),
            }
        self.projects.save_meta(pid, chapters_done=kv.count_chapters(), words_done=kv.total_words())
        self._charge_trial(int(saved.get("word_count") or 0))
        return {
            "status": "success",
            "chapter_number": chapter_number,
            "version": saved.get("version", 1),
            "word_count": saved.get("word_count"),
        }

    async def rewrite_chapter(
        self, project_id: Optional[str], chapter_number: int, instruction: str
    ) -> Dict[str, Any]:
        """单章改写（F5）：同一套 10 维质量门槛，通过后 version+1 并重导出"""
        if self.is_running:
            return {"status": "error", "code": "BUSY", "message": "已有任务在运行"}
        pid = self._resolve_project(project_id)
        kv = self.projects.kv(pid)
        existing = kv.get_chapter(chapter_number)
        if not existing:
            return {"status": "error", "code": "CHAPTER_NOT_FOUND", "message": f"第{chapter_number}章不存在"}

        agents = self._build_agents(pid)
        max_retries = max(1, int(self.config.max_retries))
        last_chapter = None
        last_failed: List[str] = []

        self.is_running = True
        try:
            for attempt in range(max_retries):
                gen_result = await agents["generation"].execute({
                    "action": "rewrite_chapter",
                    "chapter_number": chapter_number,
                    "instruction": instruction,
                    "chapter_plan": existing["plan"],
                    "previous_content": existing["content"],
                })
                if gen_result.get("status") != "success":
                    last_failed = ["改写生成失败"]
                    continue
                chapter = gen_result["chapter"]
                last_chapter = chapter
                verify_result = await agents["verification"].execute({
                    "action": "verify_chapter",
                    "chapter": chapter,
                })
                if verify_result.get("passed"):
                    await agents["memory"].execute({"action": "update_memory", "chapter": chapter})
                    saved = kv.get_chapter(chapter_number)
                    log = kv.get(f"rewrite_log_{chapter_number}", []) or []
                    log.append({
                        "instruction": instruction,
                        "version": saved.get("version", 1),
                        "at": _now(),
                    })
                    kv.set(f"rewrite_log_{chapter_number}", log)
                    export = await agents["output"].execute({"action": "export_novel"})
                    self.projects.save_meta(
                        pid,
                        chapters_done=kv.count_chapters(),
                        words_done=kv.total_words(),
                    )
                    return {
                        "status": "success",
                        "chapter_number": chapter_number,
                        "version": saved.get("version", 1),
                        "word_count": saved.get("word_count"),
                        "output_dir": export.get("output_dir"),
                        "message": "改写完成并通过 10 维校验",
                    }
                last_failed = verify_result.get("failed_dimensions", [])
        finally:
            self.is_running = False

        draft = None
        if last_chapter is not None:
            draft = agents["output"].write_draft(
                last_chapter, last_failed, reason="单章改写未通过 10 维校验"
            )
            kv.record_failure(chapter_number, last_failed, str(draft))
        return {
            "status": "draft",
            "chapter_number": chapter_number,
            "failed_dimensions": last_failed,
            "draft": str(draft) if draft else "",
            "message": "改写稿未通过校验，已保留草稿，原章节未被覆盖",
        }

    async def export_project(self, project_id: Optional[str]) -> Dict[str, Any]:
        pid = self._resolve_project(project_id)
        agents = self._build_agents(pid)
        return await agents["output"].execute({"action": "export_novel"})


def _now() -> str:
    from datetime import datetime

    return datetime.now().isoformat(timespec="seconds")


def _dump_payload(model: BaseModel) -> Dict[str, Any]:
    """兼容 pydantic v1 / v2"""
    if hasattr(model, "model_dump"):
        return model.model_dump(exclude_none=True)
    return model.dict(exclude_none=True)


# ===== FastAPI 应用 =====

ws_manager = ConnectionManager()
creator: Optional[NovelWebCreator] = None


def get_creator() -> NovelWebCreator:
    global creator
    if creator is None:
        creator = NovelWebCreator()
        logger.info(
            f"服务初始化完成: home={creator.home} mode={'mock' if creator.mock else 'live'}"
        )
    return creator


@asynccontextmanager
async def lifespan(_app: FastAPI):
    service = get_creator()
    logger.info(f"Web服务启动完成，版本 {APP_VERSION}，模式 {'mock' if service.mock else 'live'}")
    yield


class LocalOnlyMiddleware:
    """本机安全护栏（S-2，纯 ASGI 实现，避免框架中间件版本差异）

    - 仅接受 Host 为本机（127.0.0.1 / localhost / ::1）的请求；
    - 若带 Origin，必须是 http://127.0.0.1:<实际端口> 或 http://localhost:<实际端口>；
    - 所有写操作必须带自定义头 X-Gaojiang-Client，否则 403；
    - CORS 仅对本机同端口来源回写允许头。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        host = request.url.hostname or ""
        if host not in LOCAL_HOSTS:
            await _forbidden("FORBIDDEN_HOST", "仅允许本机访问（127.0.0.1 / localhost）")(scope, receive, send)
            return

        origin = request.headers.get("origin")
        origin_ok = True
        if origin:
            parsed = urlparse(origin)
            origin_ok = (
                parsed.scheme in ("http", "https")
                and (parsed.hostname or "") in LOCAL_HOSTS
                and parsed.port == request.url.port
            )
        if not origin_ok:
            await _forbidden("FORBIDDEN_ORIGIN", "Origin 不是本机同端口来源，已拒绝")(scope, receive, send)
            return

        if request.method == "OPTIONS":
            headers = _cors_headers(origin) if origin else {}
            await Response(status_code=204, headers=headers)(scope, receive, send)
            return

        if request.method in WRITE_METHODS and not request.headers.get(CLIENT_HEADER):
            await _forbidden("MISSING_CLIENT_HEADER", "写操作必须携带 X-Gaojiang-Client 请求头")(scope, receive, send)
            return

        if not origin:
            await self.app(scope, receive, send)
            return

        cors_headers = _cors_headers(origin)

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for key, value in cors_headers.items():
                    headers[key] = value
            await send(message)

        await self.app(scope, receive, send_with_cors)


def _forbidden(code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=403, content={"code": code, "message": message})


def _cors_headers(origin: str) -> Dict[str, str]:
    return {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-Gaojiang-Client",
        "Access-Control-Max-Age": "600",
        "Vary": "Origin",
    }


app = FastAPI(title="稿匠 · AI 小说创作工作台", version=APP_VERSION, lifespan=lifespan)
app.add_middleware(LocalOnlyMiddleware)


# ---------- 页面 ----------


@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/favicon.ico")
@app.get("/favicon.svg")
async def favicon():
    icon = STATIC_DIR / "favicon.svg"
    if icon.exists():
        return FileResponse(icon, media_type="image/svg+xml")
    return Response(status_code=204)


# ---------- F1 配置向导 ----------


@app.get("/api/config")
async def get_config():
    service = get_creator()
    return service.settings.status()


@app.post("/api/config")
async def save_config(payload: ConfigPayload):
    service = get_creator()
    ok, body, status = await service.settings.save(_dump_payload(payload))
    if not ok:
        return JSONResponse(status_code=status, content=body)
    service.reload_config()
    return service.settings.status()


# ---------- F3 离线授权 ----------


@app.get("/api/license")
async def get_license():
    service = get_creator()
    return service.license.status()


@app.post("/api/license")
async def activate_license(payload: LicensePayload):
    service = get_creator()
    info = service.license.activate(payload.license)
    if not info.valid:
        return JSONResponse(
            status_code=400,
            content={
                "code": info.reason,
                "message": info.message,
                "machine": service.license.status()["machine"],
            },
        )
    return {"status": "success", "license": service.license.status()}


@app.delete("/api/license")
async def deactivate_license():
    service = get_creator()
    service.license.clear()
    return {"status": "success", "license": service.license.status()}


# ---------- 状态 / 项目 ----------


@app.get("/api/status")
async def status():
    service = get_creator()
    return service.status()


@app.get("/api/diagnostics")
async def diagnostics(limit: int = 200):
    """自助诊断：返回最近日志与环境信息（不包含 API Key）"""
    service = get_creator()
    config = service.settings.status()
    return {
        "ok": True,
        "version": APP_VERSION,
        "home": str(service.home),
        "mode": "mock" if service.mock else "live",
        "log_file": str(service.config.log_file),
        "events": list(service.events)[-max(1, min(limit, 500)):],
        "config": {
            "configured": config["configured"],
            "base_url": config["base_url"],
            "pro_model": config["pro_model"],
            "output_dir": config["output_dir"],
        },
        "license": {
            "licensed": service.license.status()["licensed"],
            "machine": service.license.status()["machine"],
        },
    }


@app.get("/api/projects")
async def list_projects():
    service = get_creator()
    return {"projects": service.projects.list()}


@app.get("/api/projects/{project_id}")
async def project_detail(project_id: str):
    service = get_creator()
    if not service.projects.exists(project_id):
        return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": "项目不存在"})
    kv = service.projects.kv(project_id)
    summary = service.projects.summary(project_id)
    summary["chapters"] = [
        {
            "chapter_number": ch["plan"]["chapter_number"],
            "title": ch["plan"].get("title", ""),
            "word_count": ch["word_count"],
            "version": ch.get("version", 1),
        }
        for ch in kv.get_all_chapters()
    ]
    summary["failures"] = kv.get_failures()
    return summary


# ---------- F2 / F4 创作与续跑 ----------


@app.post("/api/create")
async def create_novel(task: NovelTask):
    service = get_creator()
    try:
        result = await service.start_novel(task)
    except TrialLimitError as exc:
        return exc.response()
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"code": "BAD_REQUEST", "message": str(exc)})
    if result.get("code") == "BUSY":
        return JSONResponse(status_code=409, content=result)
    if result.get("code") == "NOT_FOUND":
        return JSONResponse(status_code=404, content=result)
    return result


@app.post("/api/resume")
async def resume_project(task: ResumeTask):
    service = get_creator()
    try:
        result = await service.resume(task.project_id, task.max_chapters)
    except TrialLimitError as exc:
        return exc.response()
    except ValueError as exc:
        return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": str(exc)})
    if result.get("code") == "BUSY":
        return JSONResponse(status_code=409, content=result)
    return result


@app.post("/api/chapter/generate")
async def generate_chapter(payload: ChapterPayload):
    service = get_creator()
    try:
        result = await service.generate_single_chapter(payload.project_id, payload.chapter_number)
    except TrialLimitError as exc:
        return exc.response()
    except ValueError as exc:
        return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": str(exc)})
    if result.get("code") == "BUSY":
        return JSONResponse(status_code=409, content=result)
    if result.get("code") == "NO_PLAN":
        return JSONResponse(status_code=400, content=result)
    return result


# ---------- F5 单章改写 ----------


@app.post("/api/chapter/rewrite")
async def rewrite_chapter(payload: RewritePayload):
    service = get_creator()
    try:
        result = await service.rewrite_chapter(
            payload.project_id, payload.chapter_number, payload.instruction
        )
    except ValueError as exc:
        return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": str(exc)})
    if result.get("code") == "BUSY":
        return JSONResponse(status_code=409, content=result)
    if result.get("code") == "CHAPTER_NOT_FOUND":
        return JSONResponse(status_code=404, content=result)
    return result


# ---------- F7 导出 / F8 台账 ----------


@app.post("/api/export")
async def export_project(payload: ExportPayload):
    service = get_creator()
    try:
        result = await service.export_project(payload.project_id)
    except ValueError as exc:
        return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": str(exc)})
    if result.get("status") != "success":
        return JSONResponse(status_code=400, content=result)
    return result


@app.get("/api/ledger")
async def get_ledger():
    service = get_creator()
    return {
        "path": str(service.ledger.path),
        "summary": service.ledger.summary(),
        "orders": [
            {key: value for key, value in row.items() if key != "license_token"}
            for row in service.ledger.rows()
        ],
        "note": "授权码完整串只在发码人本机 orders.csv 中保存，接口默认不回显",
    }


# ---------- WebSocket ----------


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    host = websocket.url.hostname or ""
    origin = websocket.headers.get("origin")
    origin_ok = True
    if origin:
        parsed = urlparse(origin)
        origin_ok = (
            parsed.scheme in ("http", "https")
            and (parsed.hostname or "") in LOCAL_HOSTS
            and parsed.port == websocket.url.port
        )
    if host not in LOCAL_HOSTS or not origin_ok:
        await websocket.close(code=1008)
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    service = get_creator()
    # 只绑定本机回环地址，避免把无鉴权的本地服务暴露到局域网
    uvicorn.run(app, host="127.0.0.1", port=service.config.server_port)
