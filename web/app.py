"""
AI小说创作系统 - Web后端
FastAPI + WebSocket
"""

import asyncio
import json
import sys
from pathlib import Path
from typing import Dict, Any, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from loguru import logger

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.config import Config
from core.llm_client import LLMClient
from storage.kv_store import KVStore
from storage.vector_db import VectorDB

from agents.coordinator import CoordinatorAgent
from agents.world_agent import WorldAgent
from agents.character_agent import CharacterAgent
from agents.plan_agent import PlanAgent
from agents.generation_agent import GenerationAgent
from agents.verification_agent import VerificationAgent
from agents.memory_agent import MemoryAgent
from agents.output_agent import OutputAgent


class NovelTask(BaseModel):
    """小说创作任务"""
    keywords: List[str]
    genre: str
    target_words: int = 300000


class ConnectionManager:
    """WebSocket连接管理"""
    
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
    
    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)
    
    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except:
                pass


class NovelWebCreator:
    """Web版小说创作系统"""

    def __init__(self, config_path: str = "config.yaml"):
        # 项目根目录
        self.root_dir = Path(__file__).parent.parent

        # 解析配置文件路径
        config_path_obj = Path(config_path)
        if not config_path_obj.is_absolute():
            config_path_obj = self.root_dir / config_path

        self.config = Config(str(config_path_obj))

        # 数据目录使用项目根目录
        data_dir = self.root_dir / "data"
        self.kv_store = KVStore(str(data_dir / "kv_store.db"))
        self.vector_db = VectorDB(str(data_dir / "vector_db"))
        
        self.llm_pro = LLMClient(
            api_key=self.config.deepseek_api_key,
            base_url=self.config.deepseek_base_url,
            model=self.config.pro_model
        )
        
        self.llm_flash = LLMClient(
            api_key=self.config.deepseek_api_key,
            base_url=self.config.deepseek_base_url,
            model=self.config.flash_model
        )
        
        self.coordinator = CoordinatorAgent(self.llm_pro, self.kv_store)
        self.world_agent = WorldAgent(self.llm_pro, self.kv_store)
        self.character_agent = CharacterAgent(self.llm_pro, self.kv_store)
        self.plan_agent = PlanAgent(self.llm_pro, self.kv_store)
        self.generation_agent = GenerationAgent(self.llm_flash, self.kv_store)
        self.verification_agent = VerificationAgent(self.llm_pro, self.kv_store)
        self.memory_agent = MemoryAgent(self.llm_pro, self.kv_store, self.vector_db)
        # 输出目录相对于项目根目录
        output_dir = self.config.output_dir
        if not output_dir.is_absolute():
            output_dir = self.root_dir / output_dir
        self.output_agent = OutputAgent(self.llm_flash, self.kv_store, str(output_dir))
        
        self.is_running = False
        self.current_stage = ""
        self.progress = 0
    
    async def create_novel(self, keywords: list, genre: str, target_words: int, ws_manager: ConnectionManager):
        """创作小说（带WebSocket进度推送）"""
        self.is_running = True
        
        async def send_progress(stage: str, progress: int, message: str, data: dict = None):
            self.current_stage = stage
            self.progress = progress
            await ws_manager.broadcast({
                "type": "progress",
                "stage": stage,
                "progress": progress,
                "message": message,
                "data": data
            })
        
        try:
            # 阶段1: 初始化
            await send_progress("init", 5, "初始化小说...")
            await self.coordinator.execute({
                'action': 'initialize_novel',
                'keywords': keywords,
                'genre': genre,
                'target_words': target_words
            })
            
            # 阶段2: 生成世界观
            await send_progress("world", 15, "生成世界观...", {"agent": "world"})
            await ws_manager.broadcast({"type": "agent_status", "agent": "world", "status": "active"})
            world_result = await self.world_agent.execute({
                'action': 'generate_world',
                'keywords': keywords,
                'genre': genre
            })
            await ws_manager.broadcast({"type": "agent_status", "agent": "world", "status": "completed"})
            
            if world_result['status'] != 'success':
                raise Exception(f"世界观生成失败: {world_result.get('error')}")
            
            await send_progress("world", 25, f"世界观完成: {world_result['world'].get('title')}", {
                "title": world_result['world'].get('title'),
                "era": world_result['world'].get('era')
            })
            
            # 阶段3: 生成角色
            await send_progress("character", 30, "生成角色...", {"agent": "character"})
            await ws_manager.broadcast({"type": "agent_status", "agent": "character", "status": "active"})
            character_result = await self.character_agent.execute({
                'action': 'generate_characters'
            })
            await ws_manager.broadcast({"type": "agent_status", "agent": "character", "status": "completed"})
            
            if character_result['status'] != 'success':
                raise Exception(f"角色生成失败: {character_result.get('error')}")
            
            protagonist = character_result['characters'].get('protagonist', {})
            await send_progress("character", 40, f"角色完成: {protagonist.get('name')}", {
                "protagonist": protagonist.get('name'),
                "character_count": len(character_result['characters'].get('supporting', [])) + 2
            })
            
            # 阶段4: 生成规划
            await send_progress("plan", 45, "生成全书规划...", {"agent": "plan"})
            await ws_manager.broadcast({"type": "agent_status", "agent": "plan", "status": "active"})
            plan_result = await self.plan_agent.execute({
                'action': 'generate_plan',
                'target_words': target_words
            })
            await ws_manager.broadcast({"type": "agent_status", "agent": "plan", "status": "completed"})
            
            if plan_result['status'] != 'success':
                raise Exception(f"全书规划失败: {plan_result.get('error')}")
            
            book_plan = plan_result['book_plan']
            total_chapters = sum(len(v['chapters']) for v in book_plan['volumes'])
            await send_progress("plan", 50, f"规划完成: {len(book_plan['volumes'])}卷 {total_chapters}章", {
                "volumes": len(book_plan['volumes']),
                "chapters": total_chapters
            })
            
            # 阶段5: 逐章生成
            await send_progress("generate", 50, "开始生成章节...")
            await ws_manager.broadcast({"type": "agent_status", "agent": "generation", "status": "active"})
            await self._generate_all_chapters(book_plan, ws_manager, send_progress)
            await ws_manager.broadcast({"type": "agent_status", "agent": "generation", "status": "completed"})

            # 阶段5.5: 全局一致性校验
            await send_progress("verify_global", 92, "全局一致性校验...")
            await ws_manager.broadcast({"type": "agent_status", "agent": "verification", "status": "active"})
            global_verify = await self.verification_agent.execute({
                'action': 'verify_global'
            })
            await ws_manager.broadcast({"type": "agent_status", "agent": "verification", "status": "completed"})
            logger.info(f"全局校验结果: {global_verify}")

            # 阶段6: 导出
            await send_progress("export", 95, "导出小说...", {"agent": "output"})
            await ws_manager.broadcast({"type": "agent_status", "agent": "output", "status": "active"})
            export_result = await self.output_agent.execute({
                'action': 'export_novel'
            })
            await ws_manager.broadcast({"type": "agent_status", "agent": "output", "status": "completed"})
            
            if export_result['status'] != 'success':
                raise Exception(f"导出失败: {export_result.get('error')}")
            
            # 发送完成消息（type为complete，与前端匹配）
            await ws_manager.broadcast({
                "type": "complete",
                "stage": "complete",
                "progress": 100,
                "message": "小说创作完成!",
                "chapters": export_result['total_chapters'],
                "words": export_result['total_words'],
                "success_rate": 100,
                "output_dir": export_result['output_dir']
            })
            
            self.is_running = False
            return export_result
            
        except Exception as e:
            logger.error(f"创作失败: {e}")
            await ws_manager.broadcast({
                "type": "error",
                "message": str(e)
            })
            self.is_running = False
            raise
    
    async def _generate_all_chapters(self, book_plan: dict, ws_manager: ConnectionManager, send_progress):
        """生成所有章节"""
        all_chapters = []
        for volume in book_plan['volumes']:
            all_chapters.extend(volume['chapters'])
        
        total = len(all_chapters)
        current = 0
        
        for chapter_plan in all_chapters:
            current += 1
            chapter_num = chapter_plan['chapter_number']
            
            progress = 50 + int((current / total) * 45)
            await send_progress("generate", progress, f"生成第{chapter_num}章 ({current}/{total})", {
                "chapter_num": chapter_num,
                "total": total,
                "current": current
            })
            
            # 重试机制
            max_retries = self.config.max_retries
            success = False
            feedback = ""
            
            for attempt in range(max_retries):
                try:
                    # 检索上下文
                    context_result = await self.memory_agent.execute({
                        'action': 'retrieve_context',
                        'chapter_plan': chapter_plan
                    })
                    
                    # 生成章节（如果是重试，传入反馈）
                    if attempt > 0 and feedback:
                        gen_result = await self.generation_agent.execute({
                            'action': 'regenerate_chapter',
                            'chapter_number': chapter_num,
                            'feedback': feedback
                        })
                    else:
                        gen_result = await self.generation_agent.execute({
                            'action': 'generate_chapter',
                            'chapter_plan': chapter_plan,
                            'context': context_result.get('context', {})
                        })
                    
                    if gen_result['status'] != 'success':
                        raise Exception(f"生成失败: {gen_result.get('error')}")
                    
                    chapter = gen_result['chapter']
                    
                    # 校验
                    verify_result = await self.verification_agent.execute({
                        'action': 'verify_chapter',
                        'chapter': chapter
                    })
                    
                    if verify_result['status'] != 'success':
                        raise Exception(f"校验失败: {verify_result.get('error')}")
                    
                    if verify_result['passed']:
                        # 校验通过，更新记忆
                        await self.memory_agent.execute({
                            'action': 'update_memory',
                            'chapter': chapter
                        })
                        success = True
                        break
                    else:
                        # 校验失败
                        failed_dims = verify_result['failed_dimensions']
                        logger.warning(f"第{chapter_num}章校验失败 (尝试 {attempt+1}/{max_retries}): {failed_dims}")
                        
                        # 构建反馈信息
                        feedback = self._build_feedback_from_verification(verify_result)
                        
                        # 判断失败严重程度
                        serious_dims = ['字数检查', '时间线一致性', '角色状态一致性', '设定约束']
                        is_serious = any(dim in serious_dims for dim in failed_dims)
                        
                        if is_serious:
                            # 严重问题：重新规划
                            logger.warning(f"第{chapter_num}章存在严重问题，重新规划...")
                            revise_result = await self.plan_agent.execute({
                                'action': 'revise_chapter_plan',
                                'chapter_number': chapter_num,
                                'failed_dimensions': failed_dims
                            })
                            
                            if revise_result['status'] == 'success':
                                # 更新章节大纲
                                chapter_plan = revise_result['revised_chapter']
                        else:
                            # 轻微问题：重新生成（已在下次循环中处理）
                            logger.warning(f"第{chapter_num}章存在轻微问题，重新生成...")
                
                except Exception as e:
                    logger.error(f"第{chapter_num}章生成异常 (尝试 {attempt+1}/{max_retries}): {e}")
                    if attempt == max_retries - 1:
                        logger.error(f"第{chapter_num}章最终失败，跳过")
            
            if success:
                logger.info(f"✓ 第{chapter_num}章完成")
            else:
                logger.warning(f"✗ 第{chapter_num}章失败，已跳过")
    
    def _build_feedback_from_verification(self, verify_result: Dict[str, Any]) -> str:
        """从校验结果构建反馈信息"""
        failed_dims = verify_result.get('failed_dimensions', [])
        details = verify_result.get('details', [])
        
        feedback_parts = []
        
        for detail in details:
            if not detail.get('passed', True):
                name = detail.get('name', '')
                issues = detail.get('issues', [])
                suggestion = detail.get('fix_suggestion', '')
                
                if issues:
                    feedback_parts.append(f"【{name}】问题: {'; '.join(issues)}")
                if suggestion:
                    feedback_parts.append(f"建议: {suggestion}")
        
        return '\n'.join(feedback_parts) if feedback_parts else "请改进章节质量"


# 创建应用
app = FastAPI(title="AI小说创作系统")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 全局实例
ws_manager = ConnectionManager()
creator = None


@app.on_event("startup")
async def startup():
    global creator
    creator = NovelWebCreator()
    logger.info("Web服务启动完成")


@app.get("/", response_class=HTMLResponse)
async def index():
    """首页"""
    html_path = Path(__file__).parent / "static" / "index.html"
    return HTMLResponse(html_path.read_text(encoding='utf-8'))


@app.get("/api/status")
async def status():
    """获取状态"""
    return {
        "is_running": creator.is_running if creator else False,
        "stage": creator.current_stage if creator else "",
        "progress": creator.progress if creator else 0
    }


@app.post("/api/create")
async def create_novel(task: NovelTask):
    """创建小说"""
    if creator.is_running:
        return {"status": "error", "message": "已有任务在运行"}
    
    # 异步执行
    asyncio.create_task(creator.create_novel(
        keywords=task.keywords,
        genre=task.genre,
        target_words=task.target_words,
        ws_manager=ws_manager
    ))
    
    return {"status": "success", "message": "任务已启动"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket端点"""
    await ws_manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # 处理客户端消息（如果需要）
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# 挂载静态文件
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
