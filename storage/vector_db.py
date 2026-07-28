"""向量数据库封装"""

import chromadb
from typing import List, Dict, Any
from pathlib import Path
from loguru import logger


class VectorDB:
    """向量数据库（使用ChromaDB）"""
    
    def __init__(self, persist_directory: str = "./data/vector_db"):
        """初始化向量数据库"""
        self.persist_directory = Path(persist_directory)
        self.persist_directory.mkdir(parents=True, exist_ok=True)
        
        self.client = chromadb.PersistentClient(path=str(self.persist_directory))
        self.collection = self.client.get_or_create_collection(
            name="novel_content",
            metadata={"hnsw:space": "cosine"}
        )
        
        logger.info(f"向量数据库初始化完成: {self.persist_directory}")
    
    def add(self, text: str, metadata: Dict[str, Any], doc_id: str = None):
        """添加文档"""
        if doc_id is None:
            doc_id = f"doc_{self.count()}"
        
        self.collection.add(
            documents=[text],
            metadatas=[metadata],
            ids=[doc_id]
        )
        
        logger.debug(f"添加文档: {doc_id}")
    
    def add_batch(self, texts: List[str], metadatas: List[Dict[str, Any]], ids: List[str] = None):
        """批量添加文档"""
        if ids is None:
            ids = [f"doc_{i}" for i in range(len(texts))]
        
        self.collection.add(
            documents=texts,
            metadatas=metadatas,
            ids=ids
        )
        
        logger.info(f"批量添加 {len(texts)} 个文档")
    
    def search(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """搜索相似文档"""
        # 确保不超过文档数量
        current_count = self.count()
        if current_count == 0:
            return []
        
        actual_top_k = min(top_k, current_count)
        
        results = self.collection.query(
            query_texts=[query],
            n_results=actual_top_k
        )
        
        documents = []
        if results and results.get('documents') and len(results['documents']) > 0:
            for i in range(len(results['documents'][0])):
                documents.append({
                    'text': results['documents'][0][i],
                    'metadata': results['metadatas'][0][i] if results.get('metadatas') else {},
                    'distance': results['distances'][0][i] if results.get('distances') else 0.0
                })
        
        return documents
    
    def get_by_id(self, doc_id: str) -> Dict[str, Any]:
        """根据ID获取文档"""
        result = self.collection.get(ids=[doc_id])
        
        if result.get('documents') and len(result['documents']) > 0:
            return {
                'text': result['documents'][0],
                'metadata': result['metadatas'][0] if result.get('metadatas') else {}
            }
        
        return None
    
    def delete(self, doc_id: str):
        """删除文档"""
        self.collection.delete(ids=[doc_id])
        logger.debug(f"删除文档: {doc_id}")
    
    def count(self) -> int:
        """获取文档数量"""
        return self.collection.count()
    
    def clear(self):
        """清空数据库"""
        # 删除并重新创建collection
        try:
            self.client.delete_collection("novel_content")
        except Exception:
            pass
        self.collection = self.client.get_or_create_collection(
            name="novel_content",
            metadata={"hnsw:space": "cosine"}
        )
        logger.info("向量数据库已清空")
