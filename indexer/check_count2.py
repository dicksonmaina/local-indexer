import sqlite3
c = sqlite3.connect(r"C:\Users\user\local_indexer\indexer\fts_index.db")
count = c.execute("SELECT count(*) FROM files").fetchone()[0]
chunks = c.execute("SELECT count(*) FROM chunks").fetchone()[0]
print(f"Files: {count}, Chunks: {chunks}")
c.close()
