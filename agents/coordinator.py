"""总控Agent"""

from typing import Dict, Any, List
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from core.models import BookPlan, ChapterPlan
from storage.kv_store import KVStore


class CoordinatorAgent(BaseAgent):
    """总控Agent：任务分配、进度监控、冲突仲裁"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore):
        super().__init__("coordinator", llm_client)
        self.kv_store = kv_store
        self.current_chapter = 0
        self.total_chapters = 0
        self.failed_chapters = []
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行协调任务"""
        action = task.get('action')
        
        if action == 'initialize_novel':
            return await self._initialize_novel(task)
        elif action == 'check_progress':
            return await self._check_progress()
        elif action == 'handle_verification_failure':
            return await self._handle_verification_failure(task)
        elif action == 'finalize_novel':
            return await self._finalize_novel()
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _initialize_novel(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """初始化小说"""
        self.update_state("working")
        logger.info("开始初始化小说...")
        
        # 保存初始配置
        self.kv_store.set('novel_config', {
            'keywords': task.get('keywords'),
            'genre': task.get('genre'),
            'target_words': task.get('target_words')
        })
        
        self.update_state("idle")
        return {'status': 'success', 'message': '小说初始化完成'}
    
    async def _check_progress(self) -> Dict[str, Any]:
        """检查进度"""
        chapters = self.kv_store.get_all_chapters()
        self.current_chapter = len(chapters)
        
        book_plan = self.kv_store.get('book_plan')
        if book_plan:
            self.total_chapters = sum(len(v['chapters']) for v in book_plan['volumes'])
        
        return {
            'current_chapter': self.current_chapter,
            'total_chapters': self.total_chapters,
            'progress': self.current_chapter / self.total_chapters if self.total_chapters > 0 else 0,
            'failed_chapters': self.failed_chapters
        }
    
    async def _handle_verification_failure(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """处理校验失败"""
        chapter_num = task.get('chapter_number')
        failed_dims = task.get('failed_dimensions', [])
        
        logger.warning(f"第{chapter_num}章校验失败: {failed_dims}")
        
        # 判断失败严重程度
        serious_dims = ['时间线一致性', '角色状态一致性', '设定约束']
        is_serious = any(dim in serious_dims for dim in failed_dims)
        
        if is_serious:
            # 严重问题：需要重新规划
            logger.error(f"第{chapter_num}章存在严重问题，需要重新规划")
            self.failed_chapters.append({
                'chapter_number': chapter_num,
                'failed_dimensions': failed_dims,
                'action': 'revise_plan'
            })
            return {'action': 'revise_plan', 'chapter_number': chapter_num}
        else:
            # 轻微问题：重新生成
            logger.info(f"第{chapter_num}章存在轻微问题，重新生成")
            return {'action': 'regenerate', 'chapter_number': chapter_num}
    
    async def _finalize_novel(self) -> Dict[str, Any]:
        """完成小说"""
        self.update_state("working")
        logger.info("开始完成小说...")
        
        chapters = self.kv_store.get_all_chapters()
        
        # 统计信息
        total_words = sum(ch['word_count'] for ch in chapters)
        
        result = {
            'total_chapters': len(chapters),
            'total_words': total_words,
            'failed_chapters': self.failed_chapters
        }
        
        self.update_state("idle")
        return result
