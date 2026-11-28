import os
import numpy as np
import requests
from pathlib import Path
from typing import List, Dict, Any, Optional
import logging

from config import config

logger = logging.getLogger(__name__)

try:
    import lancedb
    LANCEDB_AVAILABLE = True
except ImportError:
    LANCEDB_AVAILABLE = False
    logger.warning("lancedb not installed. Vector indexing disabled.")

class VectorIndexer:
    def __init__(self, db_path: Path, model_name: str = "mxbai-embed-large:latest", dim: int = 1024, ollama_url: str = "http://100.77.185.123:11434"):
        self.db_path = db_path
        self.model_name = model_name
        self.dim = dim
        self.ollama_url = ollama_url
        self.db = None
        self.table = None
        self.model_available = None
        self._init_db()

    def _init_db(self):
        if not LANCEDB_AVAILABLE:
            return
        try:
            self.db_path.mkdir(parents=True, exist_ok=True)
            self.db = lancedb.connect(str(self.db_path))
            self._check_ollama()
            self._init_table()
        except Exception as e:
            logger.error(f"Failed to init vector DB: {e}")
            self.db = None

    def _check_ollama(self):
        try:
            r = requests.get(f"{self.ollama_url}/api/tags", timeout=5)
            r.raise_for_status()
            tags = r.json().get("models", [])
            model_names = [m.get("name", "") for m in tags]
            self.model_available = self.model_name in model_names
            if self.model_available:
                logger.info(f"Ollama embedding model available: {self.model_name}")
            else:
                logger.warning(f"Ollama model {self.model_name} not found. Available: {model_names}")
        except Exception as e:
            logger.error(f"Ollama unreachable: {e}")
            self.model_available = False

    def _init_table(self):
        if self.db is None:
            return
        try:
            if "chunks" in self.db.table_names():
                self.table = self.db.open_table("chunks")
            else:
                import pyarrow as pa
                schema = pa.schema([
                    pa.field("id", pa.string()),
                    pa.field("file_path", pa.string()),
                    pa.field("file_name", pa.string()),
                    pa.field("file_ext", pa.string()),
                    pa.field("chunk_index", pa.int32()),
                    pa.field("content", pa.string()),
                    pa.field("vector", pa.list_(pa.float32(), self.dim)),
                ])
                self.table = self.db.create_table("chunks", schema=schema, mode="overwrite")
            logger.info(f"Vector table ready: {self.table.count_rows()} rows")
        except Exception as e:
            logger.error(f"Failed to init vector table: {e}")

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not self.model_available or not texts:
            return []
        try:
            # Prefer batch embed endpoint (Ollama >=0.1.26)
            r = requests.post(
                f"{self.ollama_url}/api/embed",
                json={"model": self.model_name, "input": texts},
                timeout=60
            )
            if r.status_code == 200:
                return r.json().get("embeddings", [])
        except Exception:
            pass
        # Fallback: per-text embeddings
        out = []
        for t in texts:
            try:
                r = requests.post(
                    f"{self.ollama_url}/api/embeddings",
                    json={"model": self.model_name, "prompt": t},
                    timeout=30
                )
                r.raise_for_status()
                out.append(r.json()["embedding"])
            except Exception as e:
                logger.error(f"Embedding failed for text: {e}")
                return []
        return out

    def index_chunks(self, file_path: str, file_name: str, file_ext: str, chunks: List[str]) -> int:
        if self.table is None or not self.model_available or not chunks:
            return 0

        try:
            # Delete existing chunks for this file
            self.table.delete(f"file_path = '{file_path.replace("'", "''")}'")

            # Embed new chunks
            vectors = self.embed_texts(chunks)
            if not vectors or len(vectors) != len(chunks):
                logger.warning(f"Embedding count mismatch for {file_path}")
                return 0

            # Prepare data
            import pyarrow as pa
            data = []
            for i, (chunk, vec) in enumerate(zip(chunks, vectors)):
                data.append({
                    "id": f"{file_path}:{i}",
                    "file_path": file_path,
                    "file_name": file_name,
                    "file_ext": file_ext,
                    "chunk_index": i,
                    "content": chunk,
                    "vector": vec,
                })

            if data:
                self.table.add(data)
                return len(data)
        except Exception as e:
            logger.error(f"Vector indexing failed for {file_path}: {e}")
        return 0

    def search(self, query: str, limit: int = 20, ext_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        if self.table is None or not self.model_available:
            return []

        try:
            query_vec = self.embed_texts([query])
            if not query_vec:
                return []

            query_vector = query_vec[0]

            search = self.table.search(query_vector).limit(limit)
            if ext_filter:
                search = search.where(f"file_ext = '{ext_filter}'")

            results = search.to_list()
            return results
        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            return []

    def get_stats(self) -> Dict[str, Any]:
        if self.table is None:
            return {"enabled": False}
        try:
            return {
                "enabled": True,
                "total_vectors": self.table.count_rows(),
                "dimension": self.dim,
                "model": self.model_name,
                "db_size_mb": sum(f.stat().st_size for f in self.db_path.rglob("*") if f.is_file()) / (1024 * 1024)
            }
        except Exception as e:
            logger.error(f"Stats failed: {e}")
            return {"enabled": True, "error": str(e)}


def create_vector_indexer(config) -> VectorIndexer:
    return VectorIndexer(
        config.VECTOR_DB_PATH,
        config.EMBEDDING_MODEL,
        config.EMBEDDING_DIM
    )