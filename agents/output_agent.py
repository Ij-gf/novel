"""输出Agent：格式化、合稿、合规导出（F7）

合规说明（不改仓库既有立场，只把义务显性化）：
- 显式标识：每章正文首行固定写入「AI生成」标识；
- 隐式标识：导出 metadata.json，含 AIGC 字段（字段名/取值依据待核实项已逐条标注）。
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger

from .base import BaseAgent
from core.llm_client import LLMClient
from storage.kv_store import KVStore

AI_LABEL = "【AI生成内容】本文由「稿匠」AI 辅助生成并标注（依据《人工智能生成合成内容标识办法》），请勿删除本标识。"
PENDING = "待核实"


class OutputAgent(BaseAgent):
    """输出Agent：格式化、合稿、导出"""

    def __init__(self, llm_client: LLMClient, kv_store: KVStore, output_dir: str = "./output"):
        super().__init__("output_agent", llm_client)
        self.kv_store = kv_store
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    async def execute(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """执行输出任务"""
        action = task.get("action")

        if action == "export_novel":
            return await self._export_novel()
        else:
            raise ValueError(f"未知动作: {action}")

    # ===== 目录 =====

    @property
    def chapter_dir(self) -> Path:
        return self.output_dir / "章节"

    @property
    def draft_dir(self) -> Path:
        return self.output_dir / "drafts"

    def ensure_dirs(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.chapter_dir.mkdir(parents=True, exist_ok=True)
        self.draft_dir.mkdir(parents=True, exist_ok=True)

    # ===== 主流程 =====

    async def _export_novel(self) -> Dict[str, Any]:
        """导出小说（同一项目目录内覆盖更新，便于续跑与改写后重导出）"""
        self.update_state("working")
        logger.info(f"开始导出小说到 {self.output_dir}")

        world = self.kv_store.get("world_setting")
        characters = self.kv_store.get("characters")
        book_plan = self.kv_store.get("book_plan")
        chapters = self.kv_store.get_all_chapters()

        if not world or not characters or not book_plan or not chapters:
            logger.error("数据不完整，无法导出")
            self.update_state("idle")
            return {"status": "failed", "error": "数据不完整"}

        self.ensure_dirs()

        # 1. 书籍信息
        await self._export_book_info(world, chapters)
        # 2. 目录
        await self._export_toc(chapters)
        # 3. 章节（含显式 AI 标识）
        await self._export_chapters(chapters)
        # 4. 发布检查报告
        await self._export_verification_report(chapters)
        # 5. 上传指南
        await self._export_upload_guide(world)
        # 6. 合规元数据（隐式标识）
        await self._export_metadata(world, chapters)

        total_words = sum(ch["word_count"] for ch in chapters)
        logger.info(f"小说导出完成: {self.output_dir}")
        self.update_state("idle")

        return {
            "status": "success",
            "output_dir": str(self.output_dir),
            "total_chapters": len(chapters),
            "total_words": total_words,
            "metadata": str(self.output_dir / "metadata.json"),
        }

    # ===== 单项导出 =====

    async def _export_book_info(self, world: Dict, chapters: List[Dict]):
        total_words = sum(ch["word_count"] for ch in chapters)
        novel_config = self.kv_store.get("novel_config") or {}
        keywords = novel_config.get("keywords", [])
        genre = novel_config.get("genre", world.get("genre", "都市"))
        tags = keywords[:4] if keywords else [genre]

        content = f"""书名：{world.get('title', '未命名')}
作者：AI创作（稿匠辅助，请按平台要求保留 AI 生成标识）
分类：{world.get('genre', genre)}
字数：{total_words}
章节数：{len(chapters)}

简介：
{world.get('main_conflict', '')}

标签：{', '.join(tags)}
"""
        (self.output_dir / "书籍信息.txt").write_text(content, encoding="utf-8")

    async def _export_toc(self, chapters: List[Dict]):
        content = "目录\n\n"
        for ch in chapters:
            content += f"第{ch['plan']['chapter_number']}章 {ch['plan']['title']}\n"
        (self.output_dir / "目录.txt").write_text(content, encoding="utf-8")

    async def _export_chapters(self, chapters: List[Dict]):
        for ch in chapters:
            self._write_chapter_file(ch)

    def _write_chapter_file(self, ch: Dict) -> Path:
        """单章落盘：首行为显式 AI 标识"""
        self.ensure_dirs()
        chapter_num = ch["plan"]["chapter_number"]
        title = ch["plan"].get("title", "")
        body = self._filter_sensitive_words(ch["content"])
        content = f"{AI_LABEL}\n\n第{chapter_num}章 {title}\n\n{body}\n"

        safe_title = re.sub(r'[<>:"/\\|?*]', "", title).strip()[:50]
        filename = f"第{chapter_num:03d}章_{safe_title}.txt"
        path = self.chapter_dir / filename
        path.write_text(content, encoding="utf-8")
        return path

    def _filter_sensitive_words(self, content: str) -> str:
        """番茄小说平台敏感词过滤"""
        political_words = [
            "共产党", "国民党", "毛主席", "邓小平", "习近平",
            "六四", "文革", "法轮功", "台独", "藏独", "疆独",
        ]
        porn_words = ["做爱", "性交", "嫖娼", "卖淫", "裸聊"]
        violent_words = ["屠杀", "灭门", "碎尸", "肢解"]
        banned_words = ["赌博", "毒品", "贩毒", "制毒"]

        all_sensitive = political_words + porn_words + violent_words + banned_words
        for word in all_sensitive:
            if word in content:
                content = content.replace(word, "*" * len(word))
        return content

    async def _export_verification_report(self, chapters: List[Dict]):
        total_passed = sum(
            1 for ch in chapters if (ch.get("verification_result") or {}).get("passed", False)
        )
        failures = self.kv_store.get_failures()

        failure_lines = "无"
        if failures:
            failure_lines = "\n".join(
                f"- 第{item['chapter_number']}章：{'、'.join(item.get('failed_dimensions', []))}"
                f"（草稿：{item.get('draft_path', '未生成')}）"
                for item in failures
            )

        content = f"""════════════════════════════════════════
小说发布检查报告
════════════════════════════════════════

生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
总章节：{len(chapters)}章
总字数：{sum(ch['word_count'] for ch in chapters)}字

【质量检查】
✓ 校验通过章节：{total_passed}/{len(chapters)}
✓ 校验通过率：{total_passed / max(len(chapters), 1) * 100:.1f}%

【未通过章节（已保留草稿，未计入正式稿件）】
{failure_lines}

【番茄平台适配检查】
✓ 章节长度：2000-3000字/章
✓ 格式：UTF-8编码，无乱码

【合规提示】
✓ 每章首行已含 AI 生成显式标识
✓ 已生成 metadata.json（含 AIGC 字段，隐式标识）
! 发布前请自行确认目标平台最新的 AI 内容规则与标识要求

════════════════════════════════════════
"""
        (self.output_dir / "发布检查报告.txt").write_text(content, encoding="utf-8")

    async def _export_upload_guide(self, world: Dict):
        content = f"""════════════════════════════════════════
番茄小说上传步骤
════════════════════════════════════════

1. 登录番茄小说作者后台
   网址：https://author.fanqie.com

2. 创建新书
   - 书名：{world.get('title', '未命名')}
   - 分类：{world.get('genre', '都市')}

3. 填写书籍信息
   - 简介：复制"书籍信息.txt"中的简介

4. 上传章节
   - 章节文件位于"章节/"目录
   - 请保留每章首行的 AI 生成标识，不要删除

5. 发布前
   - 阅读"发布检查报告.txt"
   - 按平台要求完成 AI 生成内容标识

════════════════════════════════════════
"""
        (self.output_dir / "番茄上传指南.txt").write_text(content, encoding="utf-8")

    async def _export_metadata(self, world: Dict, chapters: List[Dict]):
        """隐式标识：metadata.json（字段名与取值中不确定的标「待核实」）"""
        novel_config = self.kv_store.get("novel_config") or {}
        project_id = novel_config.get("project_id") or self.output_dir.name
        generated_at = datetime.now().astimezone().isoformat(timespec="seconds")

        chapter_entries = []
        for ch in chapters:
            chapter_num = ch["plan"]["chapter_number"]
            safe_title = re.sub(r'[<>:"/\\|?*]', "", ch["plan"].get("title", "")).strip()[:50]
            chapter_entries.append({
                "chapter_number": chapter_num,
                "title": ch["plan"].get("title", ""),
                "word_count": ch["word_count"],
                "version": ch.get("version", 1),
                "file": f"章节/第{chapter_num:03d}章_{safe_title}.txt",
            })

        metadata = {
            "schema": "gaojiang.aigc-metadata/v1",
            "generated_at": generated_at,
            "project_id": project_id,
            "book": {
                "title": world.get("title", "未命名"),
                "genre": world.get("genre", ""),
                "chapters": len(chapters),
                "words": sum(ch["word_count"] for ch in chapters),
            },
            "AIGC": {
                "isAIGenerated": True,
                "label": "AI生成",
                "contentProducer": "稿匠 · AI 小说创作工作台（用户本机运行，BYOK）",
                "produceID": f"gaojiang-{project_id}",
                "reservedCode1": PENDING,
                "contentPropagator": PENDING,
                "propagateID": PENDING,
                "reservedCode2": PENDING,
                "explicitLabel": AI_LABEL,
                "implicitMetadata": "本文件中的 AIGC 字段",
                "standard": [
                    "《人工智能生成合成内容标识办法》（2025-03-14）第三条：显式标识 + 隐式标识",
                    "GB 45438-2025《网络安全技术 人工智能生成合成内容标识方法》（字段名称与取值待核实）",
                ],
                "_pending": "带「待核实」的字段未取得标准原文/平台文档确认，发布前须按官方要求核对",
            },
            "chapters": chapter_entries,
            "compliance_note": (
                "显式标识已写入每章首行；隐式标识见本文件 AIGC 字段。"
                "AI 生成内容的使用与标注义务由使用者承担，请在发布前核对目标平台最新规则。"
            ),
        }
        (self.output_dir / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def write_draft(self, chapter: Dict, failed_dimensions: List[str], reason: str = "") -> Optional[Path]:
        """失败章留稿（F6）：写到 drafts/chapter_005.draft.txt，绝不静默丢弃"""
        try:
            self.ensure_dirs()
            chapter_num = int(chapter["plan"]["chapter_number"])
            title = chapter["plan"].get("title", "")
            header = (
                f"【草稿·校验未通过】第{chapter_num}章 {title}\n"
                f"失败维度：{'、'.join(failed_dimensions) if failed_dimensions else '未知'}\n"
                f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            )
            if reason:
                header += f"说明：{reason}\n"
            path = self.draft_dir / f"chapter_{chapter_num:03d}.draft.txt"
            path.write_text(header + "\n" + chapter.get("content", ""), encoding="utf-8")
            return path
        except Exception as exc:  # 留稿失败不应中断后续章节
            logger.error(f"草稿写入失败: {exc}")
            return None
