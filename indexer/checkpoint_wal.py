import sqlite3
c = sqlite3.connect(r"C:\Users\user\local_indexer\indexer\fts_index.db")
result = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
print(f"Checkpoint result: {result}")
c.close()
