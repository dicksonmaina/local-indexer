import sys
sys.path.insert(0, r"C:\Users\user\local_indexer")

from config import config
from indexer.fts_indexer import create_fts_indexer
from indexer.vector_indexer import create_vector_indexer
from pathlib import Path

print("Loading indexers...")
fts = create_fts_indexer(config)
vec = create_vector_indexer(config)

print("Getting all files with chunks...")
with fts._conn() as conn:
    rows = conn.execute("""
        SELECT f.path, f.name, f.ext, c.chunk_index, c.content
        FROM files f
        JOIN chunks c ON f.id = c.file_id
        ORDER BY f.path, c.chunk_index
    """).fetchall()

print(f"Found {len(rows)} chunks to re-embed")

# Group by file
from collections import defaultdict
file_chunks = defaultdict(list)
for r in rows:
    file_chunks[r['path']].append({
        'name': r['name'],
        'ext': r['ext'],
        'chunk_index': r['chunk_index'],
        'content': r['content']
    })

print(f"Processing {len(file_chunks)} files...")

total = 0
for i, (path, chunks) in enumerate(file_chunks.items()):
    chunk_texts = [c['content'] for c in chunks]
    count = vec.index_chunks(path, chunks[0]['name'], chunks[0]['ext'], chunk_texts)
    total += count
    if i % 100 == 0:
        print(f"  {i}/{len(file_chunks)} files, {total} chunks embedded")

print(f"Done! Total chunks embedded: {total}")
print(f"Vector stats: {vec.get_stats()}")