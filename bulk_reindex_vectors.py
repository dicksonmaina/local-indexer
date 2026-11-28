import sys
sys.path.insert(0, r"C:\Users\user\local_indexer")

from config import config
from indexer.fts_indexer import create_fts_indexer
from pathlib import Path
import time
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

print("Loading FTS indexer...")
fts = create_fts_indexer(config)

print("Loading embedding model...")
model = SentenceTransformer("all-MiniLM-L6-v2", device='cpu')
print(f"Model loaded: {model.get_embedding_dimension()} dim")

print("Loading ChromaDB...")
client = chromadb.PersistentClient(
    path=str(config.VECTOR_DB_PATH),
    settings=Settings(anonymized_telemetry=False)
)
collection = client.get_or_create_collection(
    name="knowledge_chunks",
    metadata={"hnsw:space": "cosine"}
)
print(f"Collection count: {collection.count()}")

print("Fetching all chunks from FTS...")
with fts._conn() as conn:
    rows = conn.execute("""
        SELECT f.path, f.name, f.ext, c.chunk_index, c.content
        FROM files f
        JOIN chunks c ON f.id = c.file_id
        ORDER BY f.path, c.chunk_index
    """).fetchall()

print(f"Found {len(rows)} chunks to embed")

# Prepare all data
ids = []
documents = []
metadatas = []

for r in rows:
    chunk_id = f"{r['path']}:{r['chunk_index']}"
    ids.append(chunk_id)
    documents.append(r['content'])
    metadatas.append({
        "file_path": r['path'],
        "file_name": r['name'],
        "file_ext": r['ext'],
        "chunk_index": r['chunk_index'],
    })

print("Embedding all chunks in batches...")
batch_size = 256
total = len(documents)
start_time = time.time()

for i in range(0, total, batch_size):
    batch_docs = documents[i:i+batch_size]
    batch_ids = ids[i:i+batch_size]
    batch_meta = metadatas[i:i+batch_size]

    embeddings = model.encode(
        batch_docs,
        batch_size=batch_size,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True
    ).tolist()

    # Delete existing for these files (batch)
    file_paths = set(m['file_path'] for m in batch_meta)
    for fp in file_paths:
        existing = collection.get(where={"file_path": fp})
        if existing and existing.get("ids"):
            collection.delete(ids=existing["ids"])

    # Bulk add
    collection.add(
        ids=batch_ids,
        documents=batch_docs,
        embeddings=embeddings,
        metadatas=batch_meta
    )

    if i % (batch_size * 10) == 0:
        elapsed = time.time() - start_time
        rate = (i + len(batch_docs)) / elapsed if elapsed > 0 else 0
        remaining = total - i - len(batch_docs)
        eta = remaining / rate if rate > 0 else 0
        print(f"  {i + len(batch_docs)}/{total} chunks, {rate:.1f} chunks/sec, ETA: {eta/60:.1f}min")

elapsed = time.time() - start_time
print(f"Done! {total} chunks embedded in {elapsed/60:.1f}min ({total/elapsed:.1f} chunks/sec)")
print(f"Final collection count: {collection.count()}")