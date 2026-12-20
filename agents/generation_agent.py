"""生成Agent"""

import sys
from pathlib import Path
from typing import Dict, Any, List
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore

# 导入去AI化过滤器
sys.path.insert(0, str(Path(__file__).parent.parent))
from utils.deai_filter import filter_ai_expressions, count_ai_expressions


class GenerationAgent(BaseAgent):
    """生成Agent：生成章节正文"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore):
        super().__init__("generation_agent", llm_client)
        self.kv_store = kv_store
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行生成任务"""
        action = task.get('action')
        
        if action == 'generate_chapter':
            return await self._generate_chapter(task)
        elif action == 'regenerate_chapter':
            return await self._regenerate_chapter(task)
        elif action == 'rewrite_chapter':
            return await self._rewrite_chapter(task)
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _generate_chapter(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """生成章节"""
        self.update_state("working")
        chapter_plan = task.get('chapter_plan')
        chapter_num = chapter_plan.get('chapter_number')
        
        logger.info(f"开始生成第{chapter_num}章: {chapter_plan.get('title')}")
        
        # 获取上下文（优先使用传入的context，否则自己构建）
        context = task.get('context') or self._build_context(chapter_plan)
        
        # 生成3个候选
        candidates = await self._generate_candidates(chapter_plan, context)
        
        # 用LLM评分选择最佳候选
        best = await self._select_best_with_llm(candidates, chapter_plan)
        
        # 去AI化处理：过滤AI味表达
        ai_count_before = count_ai_expressions(best)
        best = filter_ai_expressions(best)
        ai_count_after = count_ai_expressions(best)
        
        if ai_count_before > 0:
            logger.info(f"第{chapter_num}章去AI化: 过滤了 {ai_count_before - ai_count_after} 处AI味表达")
        
        # 构建章节数据（不保存，由校验Agent保存）
        chapter_data = {
            'plan': chapter_plan,
            'content': best,
            'word_count': len(best)
        }
        
        logger.info(f"第{chapter_num}章生成完成: {len(best)}字")
        self.update_state("idle")
        
        return {
            'status': 'success',
            'chapter': chapter_data
        }
    
    async def _regenerate_chapter(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """重新生成章节"""
        chapter_num = task.get('chapter_number')
        feedback = task.get('feedback', '')
        
        logger.info(f"重新生成第{chapter_num}章，反馈: {feedback}")
        
        # 获取原大纲
        book_plan = self.kv_store.get('book_plan')
        chapter_plan = None
        for volume in book_plan['volumes']:
            for chapter in volume['chapters']:
                if chapter['chapter_number'] == chapter_num:
                    chapter_plan = chapter
                    break
        
        if not chapter_plan:
            return {'status': 'failed', 'error': f'未找到第{chapter_num}章'}
        
        # 获取上下文
        context = self._build_context(chapter_plan)
        
        # 生成候选（带反馈）
        candidates = await self._generate_candidates(chapter_plan, context, feedback)
        
        # 选择最佳
        best = self._select_best(candidates)
        
        # 去AI化处理
        ai_count_before = count_ai_expressions(best)
        best = filter_ai_expressions(best)
        ai_count_after = count_ai_expressions(best)
        
        if ai_count_before > 0:
            logger.info(f"第{chapter_num}章去AI化: 过滤了 {ai_count_before - ai_count_after} 处AI味表达")
        
        # 构建章节数据（不保存，由校验Agent保存）
        chapter_data = {
            'plan': chapter_plan,
            'content': best,
            'word_count': len(best)
        }
        
        return {
            'status': 'success',
            'chapter': chapter_data
        }
    
    async def _rewrite_chapter(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """单章改写（F5）：按作者指令重写已有章节，质量门槛与首次生成完全一致"""
        self.update_state("working")
        chapter_num = int(task.get('chapter_number'))
        instruction = (task.get('instruction') or '').strip() or '在不改变剧情走向的前提下，让文笔更自然、节奏更紧凑'

        chapter_plan = task.get('chapter_plan')
        if not chapter_plan:
            book_plan = self.kv_store.get('book_plan') or {}
            for volume in book_plan.get('volumes', []):
                for chapter in volume.get('chapters', []):
                    if int(chapter.get('chapter_number', 0)) == chapter_num:
                        chapter_plan = chapter
                        break
        if not chapter_plan:
            return {'status': 'failed', 'error': f'未找到第{chapter_num}章大纲'}

        previous_content = task.get('previous_content')
        if not previous_content:
            existing = self.kv_store.get_chapter(chapter_num)
            previous_content = existing['content'] if existing else ''

        logger.info(f"开始改写第{chapter_num}章，要求: {instruction[:80]}")

        context = self._build_context(chapter_plan)
        world = self.kv_store.get('world_setting') or {}
        characters = self.kv_store.get('characters') or {}

        base_prompt = self._build_prompt(chapter_plan, context, world, characters, feedback=instruction)
        rewrite_prompt = f"""{base_prompt}

【改写任务】
- 第{chapter_num}章已有正文（节选，供参考，不要照抄）：
{previous_content[:1200]}

- 作者的改写要求：{instruction}

请在保留本章大纲、人物设定与前文连贯性的前提下重写本章：
1. 字数仍为2000-3000字
2. 必须落实作者的改写要求
3. 章末仍要有钩子
4. 不要解释你在做什么，直接输出正文
"""
        candidates = await self.llm.generate_multiple(
            prompt=rewrite_prompt,
            n=max(1, int(task.get('n_candidates', 3))),
            temperature_range=(0.7, 0.9)
        )

        if len(candidates) > 1:
            best = await self._select_best_with_llm(candidates, chapter_plan)
        else:
            best = candidates[0]

        best = filter_ai_expressions(best)
        chapter_data = {
            'plan': chapter_plan,
            'content': best,
            'word_count': len(best),
            'rewrite_instruction': instruction,
        }
        logger.info(f"第{chapter_num}章改写完成: {len(best)}字")
        self.update_state("idle")
        return {'status': 'success', 'chapter': chapter_data}

    def _build_context(self, chapter_plan: Dict) -> Dict[str, Any]:
        """构建上下文"""
        # 获取最近3章
        recent = self.kv_store.get_recent_chapters(3)
        
        # 获取角色状态
        character_states = self.kv_store.get_all_character_states()
        
        # 获取伏笔
        pending_foreshadowing = self.kv_store.get_pending_foreshadowing()
        
        return {
            'recent_chapters': recent,
            'character_states': character_states,
            'pending_foreshadowing': pending_foreshadowing
        }
    
    async def _generate_candidates(
        self, 
        chapter_plan: Dict, 
        context: Dict, 
        feedback: str = ''
    ) -> List[str]:
        """生成多个候选"""
        world = self.kv_store.get('world_setting')
        characters = self.kv_store.get('characters')
        
        # 构建Prompt
        prompt = self._build_prompt(chapter_plan, context, world, characters, feedback)
        
        # 生成3个候选
        candidates = await self.llm.generate_multiple(
            prompt=prompt,
            n=3,
            temperature_range=(0.7, 0.9)
        )
        
        return candidates
    
    async def _select_best_with_llm(self, candidates: List[str], chapter_plan: Dict) -> str:
        """用LLM评分选择最佳候选"""
        if not candidates:
            return ""
        
        if len(candidates) == 1:
            return candidates[0]
        
        # 构建评分prompt
        candidates_text = ""
        for i, candidate in enumerate(candidates, 1):
            candidates_text += f"\n【候选{i}】\n{candidate[:1500]}...\n"
        
        prompt = f"""
你是一位资深网文编辑，请从以下3个候选中选择最好的一个。

【本章大纲】
- 标题：{chapter_plan.get('title', '')}
- 核心冲突：{chapter_plan.get('conflict', '')}
- 爽点设计：{chapter_plan.get('thrill', '无')}
- 钩子设计：{chapter_plan.get('hook', '无')}

{candidates_text}

请评估每个候选：
1. 是否包含爽点
2. 章末是否有钩子
3. 文笔是否自然，无AI味
4. 节奏是否紧凑

输出JSON：
{{
  "best_candidate": 1或2或3,
  "reason": "选择理由"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            best_idx = result.get('best_candidate', 1) - 1
            best_idx = max(0, min(best_idx, len(candidates) - 1))
            logger.info(f"LLM选择候选{best_idx + 1}: {result.get('reason', '')}")
            return candidates[best_idx]
        except Exception as e:
            logger.error(f"LLM评分失败: {e}，使用长度策略")
            # 降级：选最接近2500字的
            target = 2500
            return min(candidates, key=lambda x: abs(len(x) - target))
    
    def _build_prompt(
        self, 
        chapter_plan: Dict, 
        context: Dict, 
        world: Dict, 
        characters: Dict,
        feedback: str
    ) -> str:
        """构建生成Prompt"""
        
        # 前文摘要
        recent_summary = '\n'.join([
            f"第{ch['plan']['chapter_number']}章摘要: {ch['summary']}"
            for ch in context.get('recent_chapters', [])
        ])
        
        # 角色状态
        character_states = '\n'.join([
            f"{name}: {state}"
            for name, state in context.get('character_states', {}).items()
        ])
        
        # 伏笔
        foreshadowing = '\n'.join([
            f"- {f['description']}"
            for f in context.get('pending_foreshadowing', [])
        ])
        
        # 从novel_config获取genre，或从world推断
        novel_config = self.kv_store.get('novel_config') or {}
        genre = novel_config.get('genre', world.get('genre', '都市'))
        
        # 判断是否为开篇章节（前3章）
        chapter_num = chapter_plan.get('chapter_number', 1)
        is_opening = chapter_num <= 3
        
        # 开篇章节特殊要求
        opening_requirements = ""
        if is_opening:
            opening_requirements = f"""
【开篇章节特殊要求 - 第{chapter_num}章是开篇，极其重要！】
1. 第1章必须在500字内出现主角，并展示金手指/特殊能力
2. 前3章必须建立核心冲突，让读者知道"这本书讲什么"
3. 每章结尾必须有强钩子，让读者想点"下一章"
4. 节奏要快，不要铺垫太久，直接进冲突
5. 要有"爽点预告"，让读者期待后续发展
6. 人设要鲜明，主角性格要立住，不能模糊
7. 避免大段世界观介绍，通过剧情自然展现
"""

        prompt = f"""
你是一位在番茄小说连载的{genre}小说作者，有5年网文写作经验，擅长写爽文。

【世界观】
{world}

【角色设定】
主角: {characters.get('protagonist', {})}

【前文摘要】
{recent_summary if recent_summary else '无'}

【角色当前状态】
{character_states if character_states else '无'}

【待回收伏笔】
{foreshadowing if foreshadowing else '无'}

【本章大纲】
- 章节序号：{chapter_num}
- 章节标题：{chapter_plan.get('title', '')}
- 核心冲突：{chapter_plan.get('conflict', '')}
- 主要事件：{', '.join(chapter_plan.get('events', []))}
- 爽点设计：{chapter_plan.get('thrill', '无')}
- 钩子设计：{chapter_plan.get('hook', '无')}
- 情绪曲线：{chapter_plan.get('emotion_curve', 5)}

【写作要求】
1. 字数：2000-3000字（必须严格控制）
2. 必须包含本章的爽点设计
3. 章末必须有钩子，驱动读者继续阅读
4. 对话要符合角色性格，口语化，不要书面语
5. 描写要具体，用细节说话，不要空泛
6. 节奏要紧凑，不能有废话
7. 保持网文风格，通俗易懂，像真人写的

{opening_requirements}

【去AI化要求 - 非常重要】
1. 禁止使用以下AI味表达：
   - "值得注意的是"、"总之"、"综上所述"、"由此可见"
   - "不禁"、"忍不住"、"竟然"、"居然"（偶尔用可以，不要频繁）
   - "仿佛"、"似乎"、"宛如"（不要连续使用）
   - "他的心中"、"她的内心"（直接用动作和对话表达情感）
2. 句式要多样化，不要总是"主谓宾"结构
3. 对话要像真人说话，可以有语气词、停顿、打断
4. 描写要接地气，不要过于文艺
5. 可以适当使用网络用语、口语化表达
6. 段落不要太长，网文读者习惯短段落

【番茄小说平台特点】
1. 读者喜欢快节奏、强冲突
2. 每章都要有爽点或悬念
3. 章末钩子要强烈，让读者想点"下一章"
4. 避免大段心理描写，多用动作和对话推动剧情

【禁忌】
{', '.join(world.get('taboos', []))}

{f'【修改建议】{feedback}' if feedback else ''}

请开始写作，记住要像真人写的网文，不要有AI味：
"""
        
        return prompt
    
    def _select_best(self, candidates: List[str]) -> str:
        """选择最佳候选（简单策略：选最长的）"""
        if not candidates:
            return ""
        
        # 选择字数最接近2500字的
        target = 2500
        best = min(candidates, key=lambda x: abs(len(x) - target))
        
        return best
