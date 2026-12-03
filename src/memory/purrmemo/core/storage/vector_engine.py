import os
import threading

from src.utils.config import get_embedding_model
from src.memory.config import (
    CHROMADB_PERSIST_DIRECTORY,
    CHROMADB_EVENTS_COLLECTION_NAME,
)

from ..clock import now_iso
from ..filters import clamp_top_k
from ..scoring import similarity_from_distance
from ..utils import SingletonMeta

# 旧版本的遗留集合：全量重建时顺手删除，避免旧模型向量残留
_LEGACY_COLLECTION_NAMES = ("experiences", "graph_nodes")


class VectorEngine(metaclass=SingletonMeta):
    """事件向量引擎：懒加载 ChromaDB 与嵌入模型。"""

    def __init__(
        self,
        persist_directory=None,
        events_collection_name=None,
        embedding_model_name=None,
        client=None,
        embedding_model=None,
    ):
        self.persist_directory = (
            persist_directory
            if persist_directory is not None
            else CHROMADB_PERSIST_DIRECTORY
        )
        self.events_collection_name = (
            events_collection_name
            if events_collection_name is not None
            else CHROMADB_EVENTS_COLLECTION_NAME
        )
        self.embedding_model_name = (
            embedding_model_name
            if embedding_model_name is not None
            else get_embedding_model()
        )

        self._client = client
        self._events_collection = None
        self._embedding_model = embedding_model

        # 线程锁，防止并发初始化
        self._db_lock = threading.Lock()

        # os.makedirs 放这里没事，但不要建立 DB 连接
        os.makedirs(self.persist_directory, exist_ok=True)

    @property
    def client(self):
        if self._client is None:
            with self._db_lock:
                if self._client is None:  # 双重检查
                    from chromadb import PersistentClient
                    from chromadb.config import Settings

                    print("[Debug][Memory] Initializing ChromaDB engine...")
                    self._client = PersistentClient(
                        path=self.persist_directory,
                        settings=Settings(anonymized_telemetry=False),
                    )
        return self._client

    @property
    def events_collection(self):
        if self._events_collection is None:
            self._events_collection = self.client.get_or_create_collection(
                name=self.events_collection_name, metadata={"hnsw:space": "cosine"}
            )
        return self._events_collection

    @property
    def embedding_model(self):
        if self._embedding_model is None:
            # ONNX 推理，兼容原 SentenceTransformer 模型的权重与 tokenizer
            from src.utils.local_embedding import get_local_embedder

            print("[Debug][Memory] Loading ONNX embedding model...")
            self._embedding_model = get_local_embedder(self.embedding_model_name)
            print("[Debug][Memory] ONNX embedding model loaded.")
        return self._embedding_model

    def reset_embedding_model(self) -> None:
        """释放已加载的编码器，替换模型权重后由更新任务调用。"""
        self._embedding_model = None

    def _get_embedding(self, text, is_query=False):
        """获取文本的向量表示；查询与文档两侧前缀必须区分。"""
        if not text:
            return None
        if is_query:
            return self.embedding_model.encode_query(text).tolist()
        return self.embedding_model.encode_passage(text).tolist()

    def embed_query(self, text):
        """检索侧向量，供事件检索统一查询编码。"""
        return self._get_embedding(text, is_query=True)

    def insert_event_vector(self, event_id, content, timestamp=None):
        """插入事件向量到 ChromaDB"""
        try:
            embedding = self._get_embedding(content)
            if not embedding:
                return False

            # 使用原生 upsert，一行搞定"有则更新，无则插入"
            self.events_collection.upsert(
                ids=[event_id],
                embeddings=[embedding],
                documents=[content],
                metadatas=[{"timestamp": timestamp or now_iso()}],
            )
            return True
        except Exception as e:
            print(f"[Error][Memory] Failed to insert event vector: {e}")
            return False

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        """利用 ChromaDB 高效检索事件向量"""
        try:
            if not query_embedding:
                query_embedding = self._get_embedding(query, is_query=True)
            if not query_embedding:
                return []

            actual_top_k = clamp_top_k(top_k, self.events_collection.count())
            if actual_top_k == 0:
                return []

            results = self.events_collection.query(
                query_embeddings=[query_embedding], n_results=actual_top_k
            )

            events = []
            for i in range(len(results["ids"][0])):
                similarity = similarity_from_distance(results["distances"][0][i])
                events.append(
                    {
                        "id": results["ids"][0][i],
                        "data": {
                            "event_id": results["ids"][0][i],
                            "content": results["documents"][0][i],
                            "timestamp": results["metadatas"][0][i].get("timestamp"),
                        },
                        "score": similarity,
                    }
                )
            return events
        except Exception as e:
            print(f"[Error][Memory] ChromaDB event search failed: {e}")
            return []

    def event_similarities(self, event_ids, query_embedding):
        """批量计算事件的余弦相似度，为 BM25-only 候选补齐可比较的分数。"""
        ids = list(dict.fromkeys(event_ids))
        if not ids or not query_embedding:
            return {}
        try:
            results = self.events_collection.get(ids=ids, include=["embeddings"])
        except Exception as e:
            print(f"[Error][Memory] ChromaDB batch read failed: {e}")
            return {}

        embeddings = results.get("embeddings")
        if embeddings is None:
            return {}

        query = [float(value) for value in query_embedding]
        query_norm = sum(value * value for value in query) ** 0.5
        if query_norm == 0:
            return {}

        similarities = {}
        for event_id, embedding in zip(results.get("ids") or [], embeddings):
            if embedding is None:
                continue
            vector = [float(value) for value in embedding]
            if len(vector) != len(query):
                continue
            vector_norm = sum(value * value for value in vector) ** 0.5
            if vector_norm == 0:
                continue
            similarities[event_id] = sum(
                left * right for left, right in zip(query, vector)
            ) / (query_norm * vector_norm)
        return similarities

    def delete_event_vectors(self, event_ids):
        """批量删除事件向量（对账使用）。"""
        try:
            ids = [event_id for event_id in event_ids if event_id]
            if ids:
                self.events_collection.delete(ids=ids)
            return True
        except Exception as e:
            print(f"[Error][Memory] Failed to delete event vectors: {e}")
            return False

    def list_event_ids(self):
        """列出向量库中的事件 ID，供索引对账使用。"""
        try:
            return list(self.events_collection.get()["ids"])
        except Exception as e:
            print(f"[Error][Memory] Failed to list event vectors: {e}")
            return []

    # ── 全量重建（更换嵌入模型后使用）──

    def reset_collections(self):
        """删除事件集合与历史遗留集合，清空旧模型生成的向量。"""
        names = (self.events_collection_name, *_LEGACY_COLLECTION_NAMES)
        # 先触发懒加载：client 属性内部会取同一把不可重入锁
        client = self.client
        with self._db_lock:
            for name in names:
                try:
                    client.delete_collection(name)
                except Exception:
                    pass
            self._events_collection = None
        return True

    def _embed_passages(self, texts, batch_size=32):
        """批量编码文档侧文本；兼容返回 ndarray 或 list 的编码器。"""
        if not texts:
            return []
        try:
            vectors = self.embedding_model.encode_passage(
                list(texts), batch_size=batch_size
            )
        except TypeError:
            # 只支持单条编码的编码器（如旧测试替身）
            vectors = [self.embedding_model.encode_passage(text) for text in texts]
        if hasattr(vectors, "tolist"):
            return vectors.tolist()
        return [list(vector) for vector in vectors]

    def _rebuild_collection(self, collection, items, documents, metadatas, batch_size):
        count = 0
        for start in range(0, len(items), batch_size):
            batch = items[start : start + batch_size]
            embeddings = self._embed_passages(
                [documents[item["id"]] for item in batch], batch_size
            )
            collection.upsert(
                ids=[item["id"] for item in batch],
                embeddings=embeddings,
                documents=[documents[item["id"]] for item in batch],
                metadatas=[metadatas[item["id"]] for item in batch],
            )
            count += len(batch)
        return count

    def rebuild_event_vectors(self, items, batch_size=32):
        """按 SQLite 事件重写事件向量；``items`` 含 id/content/timestamp。"""
        items = [item for item in items if item.get("id") and item.get("content")]
        documents = {item["id"]: item["content"] for item in items}
        metadatas = {
            item["id"]: {"timestamp": item.get("timestamp") or now_iso()}
            for item in items
        }
        return self._rebuild_collection(
            self.events_collection, items, documents, metadatas, batch_size
        )

    def mark_index_model(self):
        """重建完成后把当前模型 tag 写入 collection metadata。"""
        from ..index_version import mark_index_model

        return mark_index_model(self)
