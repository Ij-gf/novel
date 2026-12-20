"""记忆Agent"""

from typing import Dict, Any
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore
from storage.vector_db import VectorDB


class MemoryAgent(BaseAgent):
    """记忆Agent：管理分层记忆"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore, vector_db: VectorDB):
        super().__init__("memory_agent", llm_client)
        self.kv_store = kv_store
        self.vector_db = vector_db
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行记忆任务"""
        action = task.get('action')
        
        if action == 'retrieve_context':
            return await self._retrieve_context(task)
        elif action == 'update_memory':
            return await self._update_memory(task)
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _retrieve_context(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """检索上下文"""
        self.update_state("working")
        chapter_plan = task.get('chapter_plan')
        
        logger.info(f"检索第{chapter_plan['chapter_number']}章上下文...")
        
        # 1. 最近3章摘要
        recent = self.kv_store.get_recent_chapters(3)
        
        # 2. 角色状态
        character_states = self.kv_store.get_all_character_states()
        
        # 3. 待回收伏笔
        pending_foreshadowing = self.kv_store.get_pending_foreshadowing()
        
        # 4. 向量检索相关片段
        relevant = self.vector_db.search(
            query=chapter_plan.get('title', ''),
            top_k=5
        )
        
        context = {
            'recent_chapters': recent,
            'character_states': character_states,
            'pending_foreshadowing': pending_foreshadowing,
            'relevant_fragments': relevant
        }
        
        self.update_state("idle")
        
        return {
            'status': 'success',
            'context': context
        }
    
    async def _update_memory(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """更新记忆"""
        self.update_state("working")
        chapter = task.get('chapter')
        chapter_num = chapter['plan']['chapter_number']
        
        logger.info(f"更新第{chapter_num}章记忆...")
        
        # 1. 保存章节（已在生成Agent中完成）
        
        # 2. 向量入库（重复改写/续跑时允许覆盖，失败不影响主流程）
        try:
            self.vector_db.add(
                text=chapter['content'],
                metadata={
                    'chapter_number': chapter_num,
                    'title': chapter['plan']['title'],
                    'summary': chapter['content'][:200]
                },
                doc_id=f"chapter_{chapter_num}"
            )
        except Exception as e:
            logger.warning(f"向量入库跳过（重复ID或后端异常）: {e}")
        
        # 3. 更新伏笔
        foreshadowing = chapter['plan'].get('foreshadowing', {})
        
        # 3.1 埋下新伏笔
        for idx, plant in enumerate(foreshadowing.get('plant', [])):
            foreshadow_id = f"fs_{chapter_num}_{idx}"
            self.kv_store.add_foreshadowing(
                foreshadow_id=foreshadow_id,
                description=plant,
                plant_chapter=chapter_num
            )
            logger.debug(f"埋下伏笔: {foreshadow_id} - {plant}")
        
        # 3.2 回收伏笔（智能匹配）
        for resolve_desc in foreshadowing.get('resolve', []):
            # 获取所有待回收伏笔
            pending = self.kv_store.get_pending_foreshadowing()
            
            # 智能匹配：查找描述最相似的伏笔
            matched_foreshadow_id = None
            max_similarity = 0
            
            for fs in pending:
                # 简单的关键词匹配
                similarity = self._calculate_similarity(resolve_desc, fs['description'])
                if similarity > max_similarity and similarity > 0.3:  # 阈值0.3
                    max_similarity = similarity
                    matched_foreshadow_id = fs['id']
            
            if matched_foreshadow_id:
                self.kv_store.resolve_foreshadowing(matched_foreshadow_id, chapter_num)
                logger.debug(f"回收伏笔: {matched_foreshadow_id} - {resolve_desc}")
            else:
                logger.warning(f"未找到匹配的伏笔: {resolve_desc}")
        
        logger.info(f"第{chapter_num}章记忆更新完成")
        self.update_state("idle")
        
        return {
            'status': 'success',
            'message': f'第{chapter_num}章记忆更新完成'
        }
    
    def _calculate_similarity(self, text1: str, text2: str) -> float:
        """
        计算两个文本的相似度（简单的关键词重叠方法）
        
        Args:
            text1: 第一个文本
            text2: 第二个文本
            
        Returns:
            相似度分数 (0-1)
        """
        # 简单的字符级重叠计算
        set1 = set(text1)
        set2 = set(text2)
        
        if not set1 or not set2:
            return 0.0
        
        intersection = set1 & set2
        union = set1 | set2
        
        return len(intersection) / len(union) if union else 0.0
