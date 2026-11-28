import sqlite3
import json
import os
import time
from pathlib import Path
from typing import List, Dict, Any, Optional, Generator
from contextlib import contextmanager
import logging

from config import config
from crawler.file_crawler import FileRecord

logger = logging.getLogger(__name__)

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA cache_size=-64000;
PRAGMA temp_store=MEMORY;

CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    ext TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    text_length INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL,
    indexed_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    FOREIGN KEY(file_id) REFERENCES files(id) ON DELETE CASCADE
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    content,
    file_path UNINDEXED,
    file_name UNINDEXED,
    file_ext UNINDEXED,
    chunk_index UNINDEXED,
    tokenize='porter unicode61'
);

CREATE INDEX IF NOT EXISTS idx_files_path ON files(path);
CREATE INDEX IF NOT EXISTS idx_files_ext ON files(ext);
CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_id);
"""

class FTSIndexer:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def index_record(self, record: FileRecord) -> int:
        """Index a file record, return file_id."""
        while True:
            try:
                with self._conn() as conn:
                    # Upsert file
                    cur = conn.execute("""
                        INSERT INTO files (path, name, ext, size, mtime, text_length, chunk_count, indexed_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%s','now'))
                        ON CONFLICT(path) DO UPDATE SET
                            name=excluded.name,
                            ext=excluded.ext,
                            size=excluded.size,
                            mtime=excluded.mtime,
                            text_length=excluded.text_length,
                            chunk_count=excluded.chunk_count,
                            indexed_at=excluded.indexed_at
                        RETURNING id
                    """, (record.path, record.name, record.ext, record.size, record.mtime,
                          record.text_length, record.chunk_count))
                    file_id = cur.fetchone()[0]

                    # Delete old chunks for this file
                    conn.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))
                    conn.execute("DELETE FROM chunks_fts WHERE file_path = ?", (record.path,))

                    # Insert new chunks
                    for i, chunk in enumerate(record.chunks):
                        token_count = len(chunk.split())
                        conn.execute("""
                            INSERT INTO chunks (file_id, chunk_index, content, token_count)
                            VALUES (?, ?, ?, ?)
                        """, (file_id, i, chunk, token_count))

                        conn.execute("""
                            INSERT INTO chunks_fts (content, file_path, file_name, file_ext, chunk_index)
                            VALUES (?, ?, ?, ?, ?)
                        """, (chunk, record.path, record.name, record.ext, i))

                    return file_id
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() or "busy" in str(e).lower():
                    time.sleep(1.0)
                    continue
                raise

    def search(self, query: str, limit: int = 20, ext_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Full-text search with optional extension filter."""
        # Escape FTS5 special characters
        escaped_query = query.replace('"', '""').replace("'", "''")
        # Wrap in quotes for phrase search, or use prefix matching
        fts_query = f'"{escaped_query}"*'

        with self._conn() as conn:
            sql = """
                SELECT
                    f.path, f.name, f.ext, f.size, f.mtime,
                    c.chunk_index, c.content,
                    bm25(chunks_fts) as rank
                FROM chunks_fts
                JOIN chunks c ON chunks_fts.rowid = c.id
                JOIN files f ON c.file_id = f.id
                WHERE chunks_fts MATCH ?
            """
            params = [fts_query]
            if ext_filter:
                sql += " AND f.ext = ?"
                params.append(ext_filter)
            sql += " ORDER BY rank LIMIT ?"
            params.append(limit)

            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def search_files(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Search files by path/name."""
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT path, name, ext, size, mtime, text_length, chunk_count
                FROM files
                WHERE path LIKE ? OR name LIKE ?
                ORDER BY
                    CASE WHEN path LIKE ? THEN 0 ELSE 1 END,
                    chunk_count DESC
                LIMIT ?
            """, (f"%{query}%", f"%{query}%", f"%{query}%", limit)).fetchall()
            return [dict(r) for r in rows]

    def get_file_chunks(self, file_path: str) -> List[Dict[str, Any]]:
        """Get all chunks for a file."""
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT c.chunk_index, c.content, c.token_count
                FROM chunks c
                JOIN files f ON c.file_id = f.id
                WHERE f.path = ?
                ORDER BY c.chunk_index
            """, (file_path,)).fetchall()
            return [dict(r) for r in rows]

    def get_stats(self) -> Dict[str, Any]:
        """Get index statistics."""
        with self._conn() as conn:
            stats = {}
            stats["total_files"] = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            stats["total_chunks"] = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            stats["total_text_chars"] = conn.execute("SELECT SUM(text_length) FROM files").fetchone()[0] or 0
            stats["by_ext"] = dict(conn.execute("SELECT ext, COUNT(*) FROM files GROUP BY ext ORDER BY COUNT(*) DESC").fetchall())
            stats["db_size_mb"] = self.db_path.stat().st_size / (1024 * 1024)
            return stats

    def vacuum(self):
        """Rebuild FTS index for optimization."""
        with self._conn() as conn:
            conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
            conn.execute("VACUUM")


def create_fts_indexer(config) -> FTSIndexer:
    return FTSIndexer(config.FTS_DB_PATH)