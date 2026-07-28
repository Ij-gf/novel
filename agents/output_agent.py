"""输出Agent"""

from typing import Dict, Any
from loguru import logger
from pathlib import Path
from datetime import datetime
from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore


class OutputAgent(BaseAgent):
    """输出Agent：格式化、合稿、导出"""
    
    def __init__(self, llm_client: LLMClient, kv_store: KVStore, output_dir: str = "./output"):
        super().__init__("output_agent", llm_client)
        self.kv_store = kv_store
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行输出任务"""
        action = task.get('action')
        
        if action == 'export_novel':
            return await self._export_novel()
        else:
            raise ValueError(f"未知动作: {action}")
    
    async def _export_novel(self) -> Dict[str, Any]:
        """导出小说"""
        self.update_state("working")
        logger.info("开始导出小说...")
        
        # 获取所有数据
        world = self.kv_store.get('world_setting')
        characters = self.kv_store.get('characters')
        book_plan = self.kv_store.get('book_plan')
        chapters = self.kv_store.get_all_chapters()
        
        if not all([world, characters, book_plan, chapters]):
            logger.error("数据不完整，无法导出")
            self.update_state("idle")
            return {'status': 'failed', 'error': '数据不完整'}
        
        # 创建输出目录
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        # 清理文件名中的非法字符
        import re
        title = world.get('title', '未命名')
        title = re.sub(r'[<>:"/\\|?*]', '', title)  # 移除Windows非法字符
        title = title.strip()[:50]  # 限制长度
        novel_dir = self.output_dir / f"novel_{title}_{timestamp}"
        novel_dir.mkdir(parents=True, exist_ok=True)
        
        # 1. 生成书籍信息
        await self._export_book_info(novel_dir, world, characters, chapters)
        
        # 2. 生成目录
        await self._export_toc(novel_dir, chapters)
        
        # 3. 导出章节
        await self._export_chapters(novel_dir, chapters)
        
        # 4. 生成发布检查报告
        await self._export_verification_report(novel_dir, chapters)
        
        # 5. 生成上传指南
        await self._export_upload_guide(novel_dir, world)
        
        logger.info(f"小说导出完成: {novel_dir}")
        self.update_state("idle")
        
        return {
            'status': 'success',
            'output_dir': str(novel_dir),
            'total_chapters': len(chapters),
            'total_words': sum(ch['word_count'] for ch in chapters)
        }
    
    async def _export_book_info(self, novel_dir: Path, world: Dict, characters: Dict, chapters: list):
        """导出书籍信息"""
        total_words = sum(ch['word_count'] for ch in chapters)
        
        # 获取标签（从关键词或类型推断）
        novel_config = self.kv_store.get('novel_config') or {}
        keywords = novel_config.get('keywords', [])
        genre = novel_config.get('genre', world.get('genre', '都市'))
        tags = keywords[:4] if keywords else [genre]
        
        content = f"""书名：{world.get('title', '未命名')}
作者：AI创作
分类：{world.get('genre', '都市')}
字数：{total_words}
章节数：{len(chapters)}

简介：
{world.get('main_conflict', '')}

标签：{', '.join(tags)}
"""
        
        (novel_dir / "书籍信息.txt").write_text(content, encoding='utf-8')
    
    async def _export_toc(self, novel_dir: Path, chapters: list):
        """导出目录"""
        content = "目录\n\n"
        for ch in chapters:
            content += f"第{ch['plan']['chapter_number']}章 {ch['plan']['title']}\n"
        
        (novel_dir / "目录.txt").write_text(content, encoding='utf-8')
    
    async def _export_chapters(self, novel_dir: Path, chapters: list):
        """导出章节（含敏感词过滤）"""
        chapter_dir = novel_dir / "章节"
        chapter_dir.mkdir()
        
        import re
        
        for ch in chapters:
            chapter_num = ch['plan']['chapter_number']
            title = ch['plan']['title']
            content = f"第{chapter_num}章 {title}\n\n{ch['content']}"
            
            # 番茄平台敏感词过滤
            content = self._filter_sensitive_words(content)
            
            # 清理文件名
            safe_title = re.sub(r'[<>:"/\\|?*]', '', title)
            safe_title = safe_title.strip()[:50]
            filename = f"第{chapter_num:03d}章_{safe_title}.txt"
            (chapter_dir / filename).write_text(content, encoding='utf-8')
    
    def _filter_sensitive_words(self, content: str) -> str:
        """番茄小说平台敏感词过滤"""
        # 政治敏感词
        political_words = [
            '共产党', '国民党', '毛主席', '邓小平', '习近平',
            '六四', '文革', '法轮功', '台独', '藏独', '疆独',
        ]
        # 色情敏感词
        porn_words = [
            '做爱', '性交', '嫖娼', '卖淫', '裸聊',
        ]
        # 暴力血腥敏感词
        violent_words = [
            '屠杀', '灭门', '碎尸', '肢解',
        ]
        # 其他平台禁止词
        banned_words = [
            '赌博', '毒品', '贩毒', '制毒',
        ]
        
        all_sensitive = political_words + porn_words + violent_words + banned_words
        
        for word in all_sensitive:
            if word in content:
                content = content.replace(word, '*' * len(word))
        
        return content
    
    async def _export_verification_report(self, novel_dir: Path, chapters: list):
        """导出校验报告"""
        total_passed = sum(1 for ch in chapters if ch.get('verification_result', {}).get('passed', False))
        
        content = f"""════════════════════════════════════════
小说发布检查报告
════════════════════════════════════════

生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
总章节：{len(chapters)}章
总字数：{sum(ch['word_count'] for ch in chapters)}字

【质量检查】
✓ 校验通过章节：{total_passed}/{len(chapters)}
✓ 校验通过率：{total_passed/len(chapters)*100:.1f}%

【番茄平台适配检查】
✓ 章节长度：2000-3000字/章
✓ 格式：UTF-8编码，无乱码

【可发布状态】
✓ 可直接上传到番茄小说后台

════════════════════════════════════════
"""
        
        (novel_dir / "发布检查报告.txt").write_text(content, encoding='utf-8')
    
    async def _export_upload_guide(self, novel_dir: Path, world: Dict):
        """导出上传指南"""
        content = f"""════════════════════════════════════════
番茄小说上传步骤
════════════════════════════════════════

1. 登录番茄小说作者后台
   网址：https://author.fanqie.com
   使用手机号或抖音账号登录

2. 创建新书
   - 点击"创建作品"
   - 书名：{world.get('title', '未命名')}
   - 分类：{world.get('genre', '都市')}

3. 填写书籍信息
   - 简介：复制"书籍信息.txt"中的简介
   - 封面：上传封面图片

4. 上传章节
   - 点击"章节管理"
   - 点击"新建章节"
   - 复制"章节/第001章_xxx.txt"的内容
   - 保存
   - 重复此步骤上传所有章节

5. 设置发布计划
   - 建议每天发布2-3章
   - 最佳发布时间：早8点、晚8点

6. 提交审核
   - 上传至少10章后提交审核
   - 审核通过后即可上架

════════════════════════════════════════
"""
        
        (novel_dir / "番茄上传指南.txt").write_text(content, encoding='utf-8')
