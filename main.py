import sys
import os
import queue
import threading
import time
import json
from pathlib import Path
from typing import List

sys.path.insert(0, str(Path(__file__).parent))

from config import config
from extractor.text_extractor import TextExtractor
from crawler.file_crawler import FileCrawler, create_chunker
from indexer.fts_indexer import create_fts_indexer
from indexer.vector_indexer import create_vector_indexer
from vault.vault_builder import VaultBuilder

import logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class IndexerPipeline:
    def __init__(self, config):
        self.config = config
        self.extractor = TextExtractor(config)
        self.chunker = create_chunker(config)
        self.crawler = FileCrawler(config, self.extractor, self.chunker)
        self.fts_indexer = create_fts_indexer(config)
        self.vector_indexer = create_vector_indexer(config)
        self.vault_builder = VaultBuilder(config)

        self.record_queue = queue.Queue(maxsize=1000)
        self.stats = {"indexed": 0, "failed": 0, "fts_chunks": 0, "vec_chunks": 0}
        self.vector_lock = threading.Lock()
        self.fts_lock = threading.Lock()

    def index_worker(self, worker_id: int):
        """Worker thread: consume records and index them."""
        logger.info(f"Worker {worker_id} started")
        while True:
            record = self.record_queue.get()
            if record is None:  # Sentinel
                self.record_queue.put(None)  # Pass to next worker
                break

            try:
                # Index to FTS
                with self.fts_lock:
                    file_id = self.fts_indexer.index_record(record)
                self.stats["fts_chunks"] += record.chunk_count

                # Index to Vector DB
                try:
                    with self.vector_lock:
                        vec_count = self.vector_indexer.index_chunks(
                            record.path, record.name, record.ext, record.chunks)
                except Exception as e:
                    logger.warning(f"Vector indexing failed for {record.path}: {e}")
                    vec_count = 0
                self.stats["vec_chunks"] += vec_count

                self.stats["indexed"] += 1

                if self.stats["indexed"] % 100 == 0:
                    logger.info(f"Progress: {self.stats['indexed']} files, "
                              f"{self.stats['fts_chunks']} FTS chunks, "
                              f"{self.stats['vec_chunks']} vector chunks")

            except Exception as e:
                logger.error(f"Indexing failed for {record.path}: {e}")
                self.stats["failed"] += 1
            finally:
                self.record_queue.task_done()

        logger.info(f"Worker {worker_id} finished")

    def run(self, roots: List[Path]):
        """Run full indexing pipeline."""
        logger.info("=" * 60)
        logger.info("STARTING FULL INDEXING PIPELINE")
        logger.info("=" * 60)
        logger.info(f"Roots: {[str(r) for r in roots]}")
        logger.info(f"FTS DB: {self.config.FTS_DB_PATH}")
        logger.info(f"Vector DB: {self.config.VECTOR_DB_PATH}")
        logger.info(f"Vault: {self.config.VAULT_PATH}")
        logger.info("=" * 60)

        start_time = time.time()

        # Start worker threads
        workers = []
        for i in range(self.config.WORKER_COUNT):
            t = threading.Thread(target=self.index_worker, args=(i,))
            t.start()
            workers.append(t)

        # Start crawler (producer)
        logger.info("Starting crawler...")
        crawl_thread = threading.Thread(
            target=self.crawler.crawl_all,
            args=(roots, self.record_queue)
        )
        crawl_thread.start()

        # Wait for crawler to finish
        crawl_thread.join()
        logger.info("Crawler finished, waiting for indexers...")

        # Wait for queue to drain
        self.record_queue.join()

        # Stop workers
        for _ in range(self.config.WORKER_COUNT):
            self.record_queue.put(None)
        for t in workers:
            t.join()

        # Build vault
        logger.info("Building Obsidian vault...")
        vault_stats = self.vault_builder.build_vault(roots)
        self.vault_builder.generate_mocs()

        elapsed = time.time() - start_time
        logger.info("=" * 60)
        logger.info("INDEXING COMPLETE")
        logger.info("=" * 60)
        logger.info(f"Time: {elapsed:.1f}s")
        logger.info(f"Files indexed: {self.stats['indexed']}")
        logger.info(f"Files failed: {self.stats['failed']}")
        logger.info(f"FTS chunks: {self.stats['fts_chunks']}")
        logger.info(f"Vector chunks: {self.stats['vec_chunks']}")
        logger.info(f"Vault: {vault_stats}")
        logger.info("=" * 60)

        # Print final stats
        fts_stats = self.fts_indexer.get_stats()
        vec_stats = self.vector_indexer.get_stats()
        logger.info(f"FTS Stats: {fts_stats}")
        logger.info(f"Vector Stats: {vec_stats}")

        return self.stats


def main():
    # Validate roots exist
    roots = [Path(r) for r in config.INDEX_ROOTS if Path(r).exists()]
    missing = [r for r in config.INDEX_ROOTS if not Path(r).exists()]

    if missing:
        logger.warning(f"Missing roots (skipped): {missing}")

    if not roots:
        logger.error("No valid roots to index!")
        return 1

    logger.info(f"Indexing {len(roots)} roots: {[str(r) for r in roots]}")

    # Run pipeline
    pipeline = IndexerPipeline(config)
    pipeline.run(roots)

    logger.info("Done! Start API server with: python -m api.server")
    return 0


if __name__ == "__main__":
    sys.exit(main())