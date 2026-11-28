import sys
sys.path.insert(0, r"C:\Users\user\local_indexer")

from config import config
from indexer.fts_indexer import create_fts_indexer
from pathlib import Path
import time
import lancedb
from sentence_transformers import SentenceTransformer
import pyarrow as pa

print("Loading FTS indexer...")
fts = create_fts_indexer(config)

print("Loading embedding model...")
model = SentenceTransformer("all-MiniLM-L6-v2", device='cpu')
print(f"Model loaded: {model.get_embedding_dimension()} dim")

print("Loading LanceDB...")
db_path = config.VECTOR_DB_PATH
db = lancedb.connect(str(db_path))

# Drop old table and create fresh
if "chunks" in db.table_names():
    db.drop_table("chunks")

schema = pa.schema([
    pa.field("id", pa.string()),
    pa.field("file_path", pa.string()),
    pa.field("file_name", pa.string()),
    pa.field("file_ext", pa.string()),
    pa.field("chunk_index", pa.int32()),
    pa.field("content", pa.string()),
    pa.field("vector", pa.list_(pa.float32(), 384)),
])
table = db.create_table("chunks", schema=schema, mode="overwrite")
print("Fresh table created")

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
file_paths = []

for r in rows:
    chunk_id = f"{r['path']}:{r['chunk_index']}"
    ids.append(chunk_id)
    documents.append(r['content'])
    file_paths.append(r['path'])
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
total_added = 0

for i in range(0, total, batch_size):
    batch_docs = documents[i:i+batch_size]
    batch_ids = ids[i:i+batch_size]
    batch_meta = metadatas[i:i+batch_size]
    batch_files = file_paths[i:i+batch_size]

    embeddings = model.encode(
        batch_docs,
        batch_size=batch_size,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True
    ).tolist()

    # Prepare data for LanceDB
    data = []
    for j, (doc, emb, meta) in enumerate(zip(batch_docs, embeddings, batch_meta)):
        data.append({
            "id": batch_ids[j],
            "file_path": meta["file_path"],
            "file_name": meta["file_name"],
            "file_ext": meta["file_ext"],
            "chunk_index": meta["chunk_index"],
            "content": doc,
            "vector": emb,
        })

    # Add to LanceDB (append mode)
    table.add(data)
    total_added += len(data)

    if i % (batch_size * 20) == 0:
        elapsed = time.time() - start_time
        rate = total_added / elapsed if elapsed > 0 else 0
        remaining = total - total_added
        eta = remaining / rate if rate > 0 else 0
        print(f"  {total_added}/{total} chunks, {rate:.1f} chunks/sec, ETA: {eta/60:.1f}min")

elapsed = time.time() - start_time
print(f"Done! {total_added} chunks embedded in {elapsed/60:.1f}min ({total_added/elapsed:.1f} chunks/sec)")
print(f"Final table count: {table.count_rows()}")

# Create index for faster search
print("Creating ANN index...")
try:
    table.create_index(
        metric="cosine",
        num_partitions=256,
        num_sub_vectors=96
    )
    print("ANN index created")
except Exception as e:
    print(f"Index creation failed (will use flat search): {e}")

print("Vector indexing complete!")