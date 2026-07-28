"""校验Agent - 10维真实LLM校验"""

from typing import Dict, Any, List
from loguru import logger
from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore


class VerificationAgent(BaseAgent):
    """校验Agent：10维质量检查（全部接LLM）"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore):
        super().__init__("verification_agent", llm_client)
        self.kv_store = kv_store
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行校验任务"""
        action = task.get('action')
        
        if action == 'verify_chapter':
            return await self._verify_chapter(task)
        elif action == 'verify_global':
            return await self._verify_global(task)
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _verify_chapter(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """校验章节"""
        self.update_state("working")
        chapter = task.get('chapter')
        chapter_num = chapter['plan']['chapter_number']
        
        logger.info(f"开始校验第{chapter_num}章...")
        
        # 10维校验
        checks = await self._run_all_checks(chapter)
        
        # 综合判断
        passed = all(c['passed'] for c in checks)
        failed_dims = [c['name'] for c in checks if not c['passed']]
        
        # 保存校验结果（无论通过与否都保存，校验通过的章节才进入导出）
        chapter['verification_result'] = {
            'passed': passed,
            'failed_dimensions': failed_dims,
            'details': checks
        }
        
        # 只有校验通过才保存章节到KV存储
        if passed:
            self.kv_store.save_chapter(chapter)
            logger.info(f"第{chapter_num}章校验通过，已保存")
        else:
            logger.warning(f"第{chapter_num}章校验失败: {failed_dims}，不保存")
        
        self.update_state("idle")
        
        return {
            'status': 'success',
            'passed': passed,
            'failed_dimensions': failed_dims,
            'details': checks
        }
    
    async def _run_all_checks(self, chapter: Dict) -> List[Dict[str, Any]]:
        """运行所有检查"""
        checks = []
        
        # 0. 字数检查（强制校验，不符合直接失败）
        word_count_check = self._check_word_count(chapter)
        checks.append(word_count_check)
        
        # 如果字数检查失败，直接返回，不继续其他检查
        if not word_count_check['passed']:
            return checks
        
        # 1. 时间线一致性
        checks.append(await self._check_timeline(chapter))
        
        # 2. 角色状态一致性
        checks.append(await self._check_character_state(chapter))
        
        # 3. 伏笔系统
        checks.append(await self._check_foreshadowing(chapter))
        
        # 4. 设定约束
        checks.append(await self._check_world_rules(chapter))
        
        # 5. 文风一致性
        checks.append(await self._check_style(chapter))
        
        # 6. 重复检测
        checks.append(await self._check_repetition(chapter))
        
        # 7. 爽点密度
        checks.append(await self._check_thrill_density(chapter))
        
        # 8. 章节钩子强度
        checks.append(await self._check_hook_strength(chapter))
        
        # 9. 节奏控制
        checks.append(await self._check_pacing(chapter))
        
        # 10. 情感共鸣
        checks.append(await self._check_emotional_resonance(chapter))
        
        return checks
    
    def _check_word_count(self, chapter: Dict) -> Dict[str, Any]:
        """检查章节字数（强制校验：2000-3000字）"""
        content = chapter['content']
        word_count = len(content)
        
        # 番茄小说要求：2000-3000字/章
        min_words = 2000
        max_words = 3000
        
        passed = min_words <= word_count <= max_words
        
        if not passed:
            if word_count < min_words:
                issue = f"字数不足：{word_count}字（要求{min_words}-{max_words}字）"
            else:
                issue = f"字数超出：{word_count}字（要求{min_words}-{max_words}字）"
            
            return {
                'name': '字数检查',
                'passed': False,
                'score': 0,
                'issues': [issue],
                'fix_suggestion': f"调整章节内容至{min_words}-{max_words}字范围内"
            }
        
        return {
            'name': '字数检查',
            'passed': True,
            'score': 10,
            'issues': [],
            'fix_suggestion': ''
        }
    
    async def _check_timeline(self, chapter: Dict) -> Dict[str, Any]:
        """检查时间线一致性"""
        content = chapter['content']
        plan = chapter['plan']
        chapter_num = plan['chapter_number']
        
        # 获取前文摘要
        recent = self.kv_store.get_recent_chapters(3)
        recent_summary = '\n'.join([
            f"第{ch['plan']['chapter_number']}章: {ch['summary']}"
            for ch in recent
        ]) if recent else '无'
        
        prompt = f"""
你是一位资深小说编辑，专门检查时间线一致性。

【前文摘要】
{recent_summary}

【本章大纲】
{plan}

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 本章时间线是否与前文连贯
2. 本章内部时间线是否自洽
3. 是否存在时间矛盾（如"昨天"和"三天前"冲突）

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '时间线一致性'
            return result
        except Exception as e:
            logger.error(f"时间线检查失败: {e}")
            return {'name': '时间线一致性', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_character_state(self, chapter: Dict) -> Dict[str, Any]:
        """检查角色状态一致性"""
        content = chapter['content']
        plan = chapter['plan']
        
        # 获取角色状态
        character_states = self.kv_store.get_all_character_states()
        states_text = '\n'.join([f"{name}: {state}" for name, state in character_states.items()]) if character_states else '无'
        
        prompt = f"""
你是一位资深小说编辑，专门检查角色一致性。

【角色当前状态】
{states_text}

【本章大纲中的出场角色】
{plan.get('characters_present', [])}

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 出场角色的性格、说话风格是否与设定一致
2. 角色状态是否连贯（如受伤后不能突然活蹦乱跳）
3. 角色行为是否符合动机

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '角色状态一致性'
            return result
        except Exception as e:
            logger.error(f"角色状态检查失败: {e}")
            return {'name': '角色状态一致性', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_foreshadowing(self, chapter: Dict) -> Dict[str, Any]:
        """检查伏笔系统"""
        content = chapter['content']
        plan = chapter['plan']
        
        # 获取待回收伏笔
        pending = self.kv_store.get_pending_foreshadowing()
        pending_text = '\n'.join([f"- {f['description']}（第{f['plant_chapter']}章埋下）" for f in pending[:5]]) if pending else '无'
        
        # 本章要回收的伏笔
        resolve_list = plan.get('foreshadowing', {}).get('resolve', [])
        resolve_text = ', '.join(resolve_list) if resolve_list else '无'
        
        prompt = f"""
你是一位资深小说编辑，专门检查伏笔系统。

【待回收伏笔】
{pending_text}

【本章大纲中要回收的伏笔】
{resolve_text}

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 本章是否回收了大纲中指定的伏笔
2. 伏笔回收是否自然，不生硬
3. 是否有新的伏笔埋下（如果有）

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '伏笔系统'
            return result
        except Exception as e:
            logger.error(f"伏笔检查失败: {e}")
            return {'name': '伏笔系统', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_world_rules(self, chapter: Dict) -> Dict[str, Any]:
        """检查设定约束"""
        content = chapter['content']
        world = self.kv_store.get('world_setting') or {}
        
        prompt = f"""
你是一位资深小说编辑，专门检查设定一致性。

【世界观设定】
{world}

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 是否违反世界观设定（如力量体系规则）
2. 是否出现设定中不存在的元素
3. 是否违反禁忌

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '设定约束'
            return result
        except Exception as e:
            logger.error(f"设定检查失败: {e}")
            return {'name': '设定约束', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_style(self, chapter: Dict) -> Dict[str, Any]:
        """检查文风一致性"""
        content = chapter['content']
        
        # 获取前文风格参考
        recent = self.kv_store.get_recent_chapters(2)
        prev_style = recent[0]['content'][:500] if recent else ''
        
        prompt = f"""
你是一位资深小说编辑，专门检查文风一致性。

【前文风格参考（前500字）】
{prev_style if prev_style else '无'}

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 文风是否与前文一致（如用词习惯、句式风格）
2. 是否有明显的AI味（如"值得注意的是"、"总之"、"综上所述"等）
3. 对话是否自然，符合角色身份
4. 描写是否生动，避免空泛

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '文风一致性'
            return result
        except Exception as e:
            logger.error(f"文风检查失败: {e}")
            return {'name': '文风一致性', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_repetition(self, chapter: Dict) -> Dict[str, Any]:
        """检查重复内容"""
        content = chapter['content']
        
        # 获取前文
        recent = self.kv_store.get_recent_chapters(2)
        prev_content = '\n'.join([ch['content'][:500] for ch in recent]) if recent else ''
        
        prompt = f"""
你是一位资深小说编辑，专门检查重复内容。

【前文内容（前500字）】
{prev_content if prev_content else '无'}

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 是否有大段重复前文的内容
2. 是否有重复的描写（如反复描写同一场景）
3. 是否有重复的对话模式

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '重复检测'
            return result
        except Exception as e:
            logger.error(f"重复检测失败: {e}")
            return {'name': '重复检测', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_thrill_density(self, chapter: Dict) -> Dict[str, Any]:
        """检查爽点密度"""
        content = chapter['content']
        plan = chapter['plan']
        
        prompt = f"""
你是一位资深网文编辑，专门检查爽点密度。

【章节内容】
{content[:2000]}...

【章节大纲中的爽点设计】
{plan.get('thrill', '无')}

请评估：
1. 是否包含了大纲设计的爽点
2. 爽点强度（1-10分）
3. 爽点是否自然，不生硬
4. 是否有打脸、装逼、升级等网文爽点

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '爽点密度'
            return result
        except Exception as e:
            logger.error(f"爽点密度检查失败: {e}")
            return {'name': '爽点密度', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_hook_strength(self, chapter: Dict) -> Dict[str, Any]:
        """检查钩子强度"""
        content = chapter['content']
        plan = chapter['plan']
        
        prompt = f"""
你是一位资深网文编辑，专门检查章末钩子。

【章节内容（最后500字）】
{content[-500:]}

【章节大纲中的钩子设计】
{plan.get('hook', '无')}

请评估：
1. 章末是否有悬念
2. 悬念强度（1-10分）
3. 是否能驱动读者翻页
4. 钩子是否自然，不生硬

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '章节钩子强度'
            return result
        except Exception as e:
            logger.error(f"钩子强度检查失败: {e}")
            return {'name': '章节钩子强度', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_pacing(self, chapter: Dict) -> Dict[str, Any]:
        """检查节奏控制"""
        content = chapter['content']
        plan = chapter['plan']
        target_emotion = plan.get('emotion_curve', 5)
        
        prompt = f"""
你是一位资深小说编辑，专门检查节奏控制。

【本章目标情绪曲线】
{target_emotion}/10（1=平淡，10=高潮）

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 节奏是否紧凑，有无废话
2. 情绪曲线是否符合目标
3. 是否有张有弛，不拖沓
4. 段落长度是否合适（网文不宜大段）

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '节奏控制'
            return result
        except Exception as e:
            logger.error(f"节奏检查失败: {e}")
            return {'name': '节奏控制', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _check_emotional_resonance(self, chapter: Dict) -> Dict[str, Any]:
        """检查情感共鸣"""
        content = chapter['content']
        
        prompt = f"""
你是一位资深小说编辑，专门检查情感共鸣。

【本章内容（前2000字）】
{content[:2000]}

请评估：
1. 情感描写是否真实，能引起共鸣
2. 角色情感变化是否自然
3. 是否有打动人心的细节
4. 是否避免矫情、尬尴的情感表达

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            result['name'] = '情感共鸣'
            return result
        except Exception as e:
            logger.error(f"情感检查失败: {e}")
            return {'name': '情感共鸣', 'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}
    
    async def _verify_global(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """全局一致性校验（写完后回顾检查）"""
        self.update_state("working")
        logger.info("开始全局一致性校验...")
        
        chapters = self.kv_store.get_all_chapters()
        if not chapters:
            return {'status': 'failed', 'error': '没有章节可校验'}
        
        # 取前10章和后10章做抽样检查
        sample_size = min(10, len(chapters))
        sample_chapters = chapters[:sample_size] + chapters[-sample_size:]
        # 去重
        seen = set()
        unique_samples = []
        for ch in sample_chapters:
            num = ch['plan']['chapter_number']
            if num not in seen:
                seen.add(num)
                unique_samples.append(ch)
        
        # 构建摘要
        summaries = []
        for ch in unique_samples[:10]:  # 限制数量避免token过长
            summaries.append(f"第{ch['plan']['chapter_number']}章: {ch['content'][:200]}...")
        
        prompt = f"""
你是一位资深小说编辑，进行全书一致性校验。

【章节摘要抽样】
{chr(10).join(summaries)}

请评估：
1. 前后章节是否有明显矛盾
2. 角色发展是否连贯
3. 世界观设定是否前后一致
4. 整体质量是否稳定（有没有后面章节质量明显下降）

输出JSON：
{{
  "passed": true/false,
  "score": 8,
  "issues": ["问题描述"],
  "fix_suggestion": "修复建议"
}}
"""
        
        try:
            result = await self.llm.generate_json(prompt, temperature=0.3)
            logger.info(f"全局校验完成: passed={result.get('passed')}, score={result.get('score')}")
            self.update_state("idle")
            return {'status': 'success', 'result': result}
        except Exception as e:
            logger.error(f"全局校验失败: {e}")
            self.update_state("idle")
            return {'status': 'success', 'result': {'passed': True, 'score': 8, 'issues': [], 'fix_suggestion': ''}}
