"""记忆系统内部配置（不对外暴露，用户无需修改）"""

import os
from src.utils.config import MEMORY_DIR

# ── ChromaDB 向量数据库 ──
CHROMADB_PERSIST_DIRECTORY = os.path.join(MEMORY_DIR, "chromadb")
CHROMADB_COLLECTION_NAME = "experiences"
CHROMADB_GRAPH_COLLECTION_NAME = "graph_nodes"
CHROMADB_EVENTS_COLLECTION_NAME = "events"

# ── 事件与画像数据库 (SQLite，新记忆模型) ──
MEMORY_DB_PATH = os.path.join(MEMORY_DIR, "memory.db")

# ── 事件数据库 (SQLite，旧结构，仅保留兼容) ──
EVENTDB_PATH = os.path.join(MEMORY_DIR, "events.db")
EVENTDB_TABLE_NAME = "events"

# ── 经验数据库 (SQLite，事实源) ──
EXPERIENCES_DB_PATH = os.path.join(MEMORY_DIR, "experiences.db")

# ── 图谱数据库 ──
GRAPHDB_PATH = os.path.join(MEMORY_DIR, "graph.pkl")
GRAPHDB_MIN_CONFIDENCE = 0.3

# ── 记忆工人 ──
MEMORY_AGENT_POLLING_INTERVAL = 5

# ── RAG 检索参数 ──
RAG_TOP_K_EVENTS = 5
RAG_TOP_K_EXPERIENCES = 5
RAG_TOP_K_GRAPH_NODES = 3
RAG_MAX_GRAPH_DEPTH = 2
