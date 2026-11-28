import sqlite3
import os

db_path = r"C:\Users\user\local_indexer\indexer\fts_index.db"
print(f"DB exists: {os.path.exists(db_path)}")
print(f"DB size: {os.path.getsize(db_path) / (1024*1024):.2f} MB")

# Check for WAL/shm files
for suffix in ['-wal', '-shm', '-journal']:
    p = db_path + suffix
    if os.path.exists(p):
        print(f"{suffix} exists: {os.path.getsize(p) / (1024*1024):.2f} MB")

# Try to access the DB
try:
    c = sqlite3.connect(db_path, timeout=10.0)
    count = c.execute("SELECT count(*) FROM files").fetchone()[0]
    print(f"DB accessible! Files count: {count}")
    c.close()
except Exception as e:
    print(f"DB access failed: {e}")
