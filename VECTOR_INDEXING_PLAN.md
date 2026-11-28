# Vector/Embedding Indexing Setup Plan

## 1. Embedding model choice

**Recommendation: `mxbai-embed-large:latest`** (already pulled in Ollama, 1024-dim).

- Ollama endpoint: `http://100.77.185.123:11434` (from `rag/config.json`).
- Tag check (`curl http://100.77.185.123:11434/api/tags`) — endpoint not reachable during research; confirm pulled models before running. If only `mxbai-embed-large` is available, use it. If `nomic-embed-text` is pulled and disk is critical, use nomic (768-dim) for ~25% smaller vectors.
- Avoid `all-MiniLM-L6-v2` (sentence-transformers, local CPU) — it adds ~80MB model + torch dependency and is lower quality than Ollama-served embeddings.

Dims: mxbai=1024, nomic=768, MiniLM=384.

## 2. config.py changes (lines 88-91)

```python
# Embedding model - Ollama-served (space-efficient, no local torch)
EMBEDDING_MODEL: str = "mxbai-embed-large:latest"
EMBEDDING_DIM: int = 1024
EMBEDDING_BATCH_SIZE: int = 16
OLLAMA_BASE_URL: str = "http://100.77.185.123:11434"
```

For nomic: dim=768, model="nomic-embed-text".

## 3. vector_indexer.py changes

Replace SentenceTransformer with Ollama HTTP client:

```python
import requests

class VectorIndexer:
    def __init__(self, db_path, model_name="mxbai-embed-large:latest", dim=1024,
                 ollama_url="http://100.77.185.123:11434"):
        self.ollama_url = ollama_url
        ...
    def _init_model(self):
        # verify reachability
        try:
            r = requests.get(f"{self.ollama_url}/api/tags", timeout=5)
            self.model = self.model_name  # store name only
        except Exception as e:
            logger.error(f"Ollama unreachable: {e}"); self.model = None

    def embed_texts(self, texts):
        if not texts: return []
        out = []
        for t in texts:
            r = requests.post(f"{self.ollama_url}/api/embeddings",
                             json={"model": self.model_name, "prompt": t}, timeout=30)
            out.append(r.json()["embedding"])
        # batch via /api/embed if available for speed
        return out
```

Prefer `POST /api/embed` with `input: [texts]` (Ollama >=0.1.26) for batch efficiency. Keep `convert_to_numpy`/normalize via numpy. LanceDB float32 storage unchanged.

Availability check: change `LANCEDB_AVAILABLE` to check `lancedb` only (drop sentence-transformers import).

## 4. main.py re-enable (lines 54-58)

```python
with self.vector_lock:
    vec_count = self.vector_indexer.index_chunks(
        record.path, record.name, record.ext, record.chunks)
self.stats["vec_chunks"] += vec_count
```

Wrap in try/except to not fail the whole file on vector errors; keep FTS authoritative.

## 5. Disk-efficient settings

- LanceDB: default Arrow IPC; vectors float32 (already). Use `mode="append"` not overwrite per file (already delete-then-add). Consider IVF-PQ index only after >100k rows to save ~4x; skip for small corpora.
- Batch embeddings: 16 texts/request to Ollama; reduces HTTP overhead.
- Chunk size already 512 tokens; keep. Avoid storing full content twice — FTS already stores content; vector table stores content for retrieval. Could drop `content` field and join via FTS, but breaks search UX. Keep for now.
- Compression: LanceDB supports zstd on columns; enable via table optimize: `table.optimize()` (compacts fragments). Run periodically.
- Estimate: 10k chunks × 1024-dim float32 = 40MB vectors + metadata ~10MB + FTS db. Total vector_db ~60-80MB for 10k chunks. With ~3GB free, safe for ~300k chunks (~2.4GB).

## 6. Verification

1. `curl http://100.77.185.123:11434/api/tags` confirm model.
2. `python -c "import lancedb, requests; print('ok')"`.
3. Run `python main.py` on a small root; check `vector_db` size and `get_stats()`.
4. Query via `vector_indexer.search("test", limit=5)`.

## Files to edit
- `C:\Users\user\local_indexer\config.py`
- `C:\Users\user\local_indexer\indexer\vector_indexer.py`
- `C:\Users\user\local_indexer\main.py`
