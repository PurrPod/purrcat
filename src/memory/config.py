"""记忆系统内部配置（不对外暴露，用户无需修改）"""

import os
from src.utils.config import MEMORY_DIR

# ── ChromaDB 向量数据库 ──
CHROMADB_PERSIST_DIRECTORY = os.path.join(MEMORY_DIR, "chromadb")
CHROMADB_EVENTS_COLLECTION_NAME = "events"

# ── 事件与画像数据库 (SQLite) ──
MEMORY_DB_PATH = os.path.join(MEMORY_DIR, "memory.db")
