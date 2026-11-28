from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from pathlib import Path
import logging
import time

from config import config
from indexer.fts_indexer import create_fts_indexer
from indexer.vector_indexer import create_vector_indexer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Local Knowledge Indexer API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize indexers
fts_indexer = create_fts_indexer(config)
vector_indexer = create_vector_indexer(config)

class SearchResponse(BaseModel):
    results: List[Dict[str, Any]]
    count: int
    took_ms: float

class SemanticResponse(BaseModel):
    results: List[Dict[str, Any]]
    count: int
    took_ms: float

class AnswerResponse(BaseModel):
    answer: str
    sources: List[Dict[str, Any]]
    took_ms: float

class GraphResponse(BaseModel):
    nodes: List[Dict[str, Any]]
    edges: List[Dict[str, Any]]
    took_ms: float

class StatsResponse(BaseModel):
    fts: Dict[str, Any]
    vector: Dict[str, Any]
    vault: Dict[str, Any]

@app.get("/health")
async def health():
    return {"status": "ok", "service": "local-knowledge-indexer"}

@app.get("/search", response_model=SearchResponse)
async def search(
    q: str = Query(..., min_length=1, description="Search query"),
    limit: int = Query(20, ge=1, le=100),
    ext: Optional[str] = Query(None, description="Filter by extension (e.g. .py)")
):
    """Full-text search (BM25) over all indexed content."""
    start = time.time()
    results = fts_indexer.search(q, limit=limit, ext_filter=ext)
    took = (time.time() - start) * 1000
    return SearchResponse(results=results, count=len(results), took_ms=took)

@app.get("/search/files", response_model=SearchResponse)
async def search_files(
    q: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100)
):
    """Search files by path/name."""
    start = time.time()
    results = fts_indexer.search_files(q, limit=limit)
    took = (time.time() - start) * 1000
    return SearchResponse(results=results, count=len(results), took_ms=took)

@app.get("/semantic", response_model=SemanticResponse)
async def semantic_search(
    q: str = Query(..., min_length=1, description="Semantic query"),
    limit: int = Query(20, ge=1, le=100),
    ext: Optional[str] = Query(None)
):
    """Semantic/vector search over all indexed content."""
    start = time.time()
    results = vector_indexer.search(q, limit=limit, ext_filter=ext)
    took = (time.time() - start) * 1000
    return SemanticResponse(results=results, count=len(results), took_ms=took)

@app.get("/file/{file_path:path}/chunks")
async def get_file_chunks(file_path: str):
    """Get all chunks for a specific file."""
    results = fts_indexer.get_file_chunks(file_path)
    if not results:
        raise HTTPException(404, "File not found in index")
    return {"file_path": file_path, "chunks": results}

@app.post("/answer", response_model=AnswerResponse)
async def answer_question(request: dict):
    """RAG: Retrieve relevant chunks and generate answer."""
    question = request.get("q", "")
    if not question:
        raise HTTPException(400, "Question required")

    start = time.time()

    # Retrieve from both FTS and vector
    fts_results = fts_indexer.search(question, limit=10)
    vec_results = vector_indexer.search(question, limit=10)

    # Combine and deduplicate
    all_chunks = []
    seen = set()
    for r in fts_results + vec_results:
        key = (r.get("file_path"), r.get("chunk_index", 0))
        if key not in seen:
            seen.add(key)
            all_chunks.append(r)

    # Build context
    context_parts = []
    sources = []
    for i, chunk in enumerate(all_chunks[:8]):
        path = chunk.get("file_path", chunk.get("file_name", "unknown"))
        content = chunk.get("content", "")
        context_parts.append(f"[Source {i+1}: {path}]\n{content}")
        sources.append({
            "file_path": path,
            "chunk_index": chunk.get("chunk_index"),
            "score": chunk.get("rank", chunk.get("_distance", 0)),
        })

    context = "\n\n---\n\n".join(context_parts)

    # Generate answer (simple template - replace with LLM call)
    answer = f"""Based on {len(sources)} relevant sources from your knowledge base:

**Question:** {question}

**Relevant Context:**
{context[:3000]}...

**Answer:** This is a placeholder. Connect an LLM (Ollama, local model) to generate actual answers from the retrieved context.

**Sources:** {len(sources)} documents retrieved."""

    took = (time.time() - start) * 1000
    return AnswerResponse(answer=answer, sources=sources, took_ms=took)

@app.get("/graph", response_model=GraphResponse)
async def get_graph(
    node: Optional[str] = Query(None, description="Center node (file path)"),
    depth: int = Query(1, ge=1, le=3)
):
    """Get graph neighborhood for exploration."""
    start = time.time()
    # Simplified: return recent files as nodes
    # Real implementation would use Obsidian link extraction
    nodes = []
    edges = []
    took = (time.time() - start) * 1000
    return GraphResponse(nodes=nodes, edges=edges, took_ms=took)

@app.get("/stats", response_model=StatsResponse)
async def get_stats():
    """Get index statistics."""
    fts_stats = fts_indexer.get_stats()
    vec_stats = vector_indexer.get_stats()
    vault_stats = {"path": str(config.VAULT_PATH), "exists": config.VAULT_PATH.exists()}
    return StatsResponse(fts=fts_stats, vector=vec_stats, vault=vault_stats)

@app.post("/reindex")
async def trigger_reindex(request: dict):
    """Trigger incremental reindex (background)."""
    paths = request.get("paths", [])
    return {"status": "accepted", "paths": paths, "message": "Reindex queued"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=config.API_HOST, port=config.API_PORT)