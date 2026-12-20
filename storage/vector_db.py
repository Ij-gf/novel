"""向量数据库封装

优先使用 ChromaDB；当 chromadb 未安装或初始化失败时，退化为本地关键词检索实现，
保证「无依赖 / 离线」环境下服务也能启动（Windows 上 chromadb 编译失败是已知风险 R9）。
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from loguru import logger

try:  # pragma: no cover - 环境相关
    import chromadb

    _HAS_CHROMA = True
except Exception:  # pragma: no cover
    chromadb = None
    _HAS_CHROMA = False


class _FallbackCollection:
    """纯 Python 兜底实现：按字符重叠度检索，落盘为 jsonl"""

    def __init__(self, path: Path):
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self.file = self.path / "fallback_docs.jsonl"
        self.docs: List[Dict[str, Any]] = []
        if self.file.exists():
            for line in self.file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        self.docs.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

    def add(self, documents: List[str], metadatas: List[Dict[str, Any]], ids: List[str]):
        existing = {doc["id"] for doc in self.docs}
        with open(self.file, "a", encoding="utf-8") as f:
            for doc_id, text, meta in zip(ids, documents, metadatas):
                record = {"id": doc_id, "text": text, "metadata": meta}
                if doc_id in existing:
                    self.docs = [d for d in self.docs if d["id"] != doc_id]
                self.docs.append(record)
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def query(self, query_texts: List[str], n_results: int) -> Dict[str, Any]:
        query = query_texts[0] if query_texts else ""
        query_set = set(query)

        def score(doc: Dict[str, Any]) -> float:
            text_set = set(str(doc.get("text", ""))[:2000])
            if not text_set:
                return 0.0
            return len(query_set & text_set) / len(query_set | text_set)

        ranked = sorted(self.docs, key=score, reverse=True)[:n_results]
        return {
            "documents": [[doc["text"] for doc in ranked]],
            "metadatas": [[doc.get("metadata", {}) for doc in ranked]],
            "distances": [[1 - score(doc) for doc in ranked]],
        }

    def get(self, ids: List[str]) -> Dict[str, Any]:
        found = [doc for doc in self.docs if doc["id"] in ids]
        return {
            "documents": [doc["text"] for doc in found],
            "metadatas": [doc.get("metadata", {}) for doc in found],
        }

    def delete(self, ids: List[str]):
        self.docs = [doc for doc in self.docs if doc["id"] not in ids]
        self.file.write_text(
            "\n".join(json.dumps(doc, ensure_ascii=False) for doc in self.docs), encoding="utf-8"
        )

    def count(self) -> int:
        return len(self.docs)


class VectorDB:
    """向量数据库（ChromaDB 优先，缺失时自动降级）"""

    def __init__(self, persist_directory: str = "./data/vector_db"):
        self.persist_directory = Path(persist_directory)
        self.persist_directory.mkdir(parents=True, exist_ok=True)
        self.backend = "fallback"

        if _HAS_CHROMA:
            try:
                self.client = chromadb.PersistentClient(path=str(self.persist_directory))
                self.collection = self.client.get_or_create_collection(
                    name="novel_content", metadata={"hnsw:space": "cosine"}
                )
                self.backend = "chromadb"
            except Exception as exc:  # pragma: no cover
                logger.warning(f"ChromaDB 初始化失败，降级为本地检索: {exc}")
                self.collection = _FallbackCollection(self.persist_directory)
        else:
            logger.warning("未安装 chromadb，使用本地关键词检索（不影响流程）")
            self.collection = _FallbackCollection(self.persist_directory)

        logger.debug(f"向量数据库初始化完成: {self.persist_directory} ({self.backend})")

    def add(self, text: str, metadata: Dict[str, Any], doc_id: str = None):
        """添加文档"""
        if doc_id is None:
            doc_id = f"doc_{self.count()}"
        self.collection.add(documents=[text], metadatas=[metadata], ids=[doc_id])
        logger.debug(f"添加文档: {doc_id}")

    def add_batch(self, texts: List[str], metadatas: List[Dict[str, Any]], ids: List[str] = None):
        """批量添加文档"""
        if ids is None:
            ids = [f"doc_{i}" for i in range(len(texts))]
        self.collection.add(documents=texts, metadatas=metadatas, ids=ids)
        logger.info(f"批量添加 {len(texts)} 个文档")

    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """搜索相似文档"""
        current_count = self.count()
        if current_count == 0:
            return []
        actual_top_k = min(top_k, current_count)
        results = self.collection.query(query_texts=[query], n_results=actual_top_k)

        documents = []
        if results and results.get("documents") and len(results["documents"]) > 0:
            for i in range(len(results["documents"][0])):
                documents.append({
                    "text": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i] if results.get("metadatas") else {},
                    "distance": results["distances"][0][i] if results.get("distances") else 0.0,
                })
        return documents

    def get_by_id(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """根据ID获取文档"""
        result = self.collection.get(ids=[doc_id])
        if result.get("documents") and len(result["documents"]) > 0:
            return {
                "text": result["documents"][0],
                "metadata": result["metadatas"][0] if result.get("metadatas") else {},
            }
        return None

    def delete(self, doc_id: str):
        self.collection.delete(ids=[doc_id])
        logger.debug(f"删除文档: {doc_id}")

    def count(self) -> int:
        return self.collection.count()

    def clear(self):
        """清空数据库"""
        try:
            self.client.delete_collection("novel_content")
        except Exception:
            pass
        if _HAS_CHROMA:
            self.collection = self.client.get_or_create_collection(
                name="novel_content", metadata={"hnsw:space": "cosine"}
            )
        else:
            self.collection = _FallbackCollection(self.persist_directory)
        logger.info("向量数据库已清空")
