import os
import json
import queue
import threading
import time
from pathlib import Path
from typing import Generator, List, Optional, Callable
from dataclasses import dataclass, asdict
import logging

from config import config
from extractor.text_extractor import TextExtractor

logger = logging.getLogger(__name__)

@dataclass
class FileRecord:
    path: str
    name: str
    ext: str
    size: int
    mtime: float
    text: Optional[str]
    text_length: int
    chunks: List[str]
    chunk_count: int

class FileCrawler:
    def __init__(self, config, extractor: TextExtractor, chunker: Callable):
        self.config = config
        self.extractor = extractor
        self.chunker = chunker
        self.stats = {
            "total_files": 0,
            "indexed_files": 0,
            "skipped_files": 0,
            "failed_files": 0,
            "total_bytes": 0,
            "total_chunks": 0,
        }
        self._lock = threading.Lock()
        self._stop_event = threading.Event()

    def should_skip_dir(self, dir_name: str) -> bool:
        return dir_name in self.config.SKIP_DIRS or dir_name.startswith('.')

    def should_index_file(self, file_path: Path) -> bool:
        if file_path.suffix.lower() in self.config.SKIP_EXTS:
            return False
        if file_path.suffix.lower() not in self.config.DOCUMENT_EXTS:
            return False
        try:
            size_mb = file_path.stat().st_size / (1024 * 1024)
            if size_mb > self.config.MAX_FILE_SIZE_MB:
                return False
        except OSError:
            return False
        return True

    def walk(self, root: Path) -> Generator[Path, None, None]:
        """Walk directory tree, yielding files to index."""
        vault_root = Path(config.VAULT_PATH).resolve() if config.VAULT_PATH else None
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not self.should_skip_dir(d)]
            # Skip vault directory to avoid double-crawl (vault hardlinks source files)
            if vault_root:
                dirpath_resolved = Path(dirpath).resolve()
                if vault_root in dirpath_resolved.parents or dirpath_resolved == vault_root:
                    dirnames[:] = []
                    continue
            for fname in filenames:
                fpath = Path(dirpath) / fname
                if self.should_index_file(fpath):
                    yield fpath

    def process_file(self, file_path: Path) -> Optional[FileRecord]:
        """Process a single file: extract text, chunk it."""
        try:
            meta = self.extractor.extract_with_metadata(file_path)
            text = meta.get("text")
            chunks = self.chunker(text) if text else []

            record = FileRecord(
                path=meta["path"],
                name=meta["name"],
                ext=meta["ext"],
                size=meta["size"],
                mtime=meta["mtime"],
                text=text,
                text_length=meta["text_length"],
                chunks=chunks,
                chunk_count=len(chunks),
            )

            with self._lock:
                self.stats["indexed_files"] += 1
                self.stats["total_bytes"] += meta["size"]
                self.stats["total_chunks"] += len(chunks)

            return record

        except Exception as e:
            logger.warning(f"Failed to process {file_path}: {e}")
            with self._lock:
                self.stats["failed_files"] += 1
            return None

    def crawl_root(self, root: Path, output_queue: queue.Queue):
        """Crawl a single root directory."""
        logger.info(f"Crawling: {root}")
        for file_path in self.walk(root):
            if self._stop_event.is_set():
                break
            with self._lock:
                self.stats["total_files"] += 1
            record = self.process_file(file_path)
            if record:
                output_queue.put(record)

    def crawl_all(self, roots: List[Path], output_queue: queue.Queue, progress_callback: Optional[Callable] = None):
        """Crawl all roots in parallel."""
        threads = []
        for root in roots:
            if not root.exists():
                logger.warning(f"Root does not exist: {root}")
                continue
            t = threading.Thread(target=self.crawl_root, args=(root, output_queue))
            t.start()
            threads.append(t)

        for t in threads:
            t.join()

        output_queue.put(None)  # Sentinel

    def stop(self):
        self._stop_event.set()

    def get_stats(self) -> dict:
        with self._lock:
            return self.stats.copy()


def simple_chunker(text: str, chunk_size: int = 512, overlap: int = 50) -> List[str]:
    """Simple word-based chunker (token approximation)."""
    if not text:
        return []
    words = text.split()
    if len(words) <= chunk_size:
        return [text]
    chunks = []
    for i in range(0, len(words), chunk_size - overlap):
        chunk = " ".join(words[i:i + chunk_size])
        if len(chunk.split()) >= 20:  # Minimum chunk size
            chunks.append(chunk)
        if i + chunk_size >= len(words):
            break
    return chunks


def create_chunker(config):
    return lambda text: simple_chunker(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)