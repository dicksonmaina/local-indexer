import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Set

@dataclass
class Config:
    # Root directories to index (priority order - documents first)
    INDEX_ROOTS: List[str] = field(default_factory=lambda: [
        "C:\\",
        r"C:\Users\user\Documents",
        r"C:\Users\user\Downloads",
        r"C:\Users\user\Desktop",
        r"C:\Users\user\Projects",
        r"C:\Users\user\workspace",
        r"C:\Users\user\knowledge",
        r"C:\Users\user\RAG",
        r"C:\Users\user\scripts",
        r"C:\Users\user\tools",
        r"C:\Users\user\media",
        r"C:\Users\user\docs",
        r"C:\Users\user\skills",
        r"C:\Users\user\ai-engineering-from-scratch",
        r"C:\Users\user\commerce-starter",
        r"C:\Users\user\deploy-pipeline",
        r"C:\Users\user\django-textbooks",
        r"C:\Users\user\compression-books",
        r"C:\Users\user\kilo-nginx",
        r"C:\Users\user\openworker",
        r"C:\Users\user\SSH-Switch",
        r"C:\Users\user\telegram_digest",
        r"C:\Users\user\termagent",
        r"C:\Users\user\whatsapp-bridge",
        r"C:\Users\user\local_indexer\textbooks",
    ])

    # Directories to skip entirely (caches, venvs, node_modules, system dirs, etc.)
    SKIP_DIRS: Set[str] = field(default_factory=lambda: {
        ".git", "__pycache__", "node_modules", ".venv", "venv", "env",
        ".cache", ".pytest_cache", ".mypy_cache", ".ruff_cache",
        "dist", "build", "target", ".next", ".nuxt", ".output",
        ".vscode", ".idea", ".vs", ".fleet",
        "logs", "log", "tmp", "temp", ".tmp",
        ".obsidian", ".trash", ".github", ".gitlab",
        # System directories - mostly non-indexable binaries, crawling them stalls the indexer
        "Windows", "Program Files", "Program Files (x86)", "ProgramData",
        "$Recycle.Bin", "System Volume Information", "Recovery",
        "PerfLogs", "AppData", "LocalLow",
    })

    # File extensions to index (prioritize documents)
    DOCUMENT_EXTS: Set[str] = field(default_factory=lambda: {
        # Documents (highest priority)
        ".pdf", ".md", ".txt", ".rst", ".adoc", ".asciidoc",
        ".docx", ".doc", ".odt", ".rtf", ".tex",
        # Code
        ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".cpp", ".c", ".h", ".hpp",
        ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".scala",
        ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd",
        ".sql", ".r", ".m", ".jl", ".lua", ".pl", ".pm",
        # Config/Data
        ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
        ".xml", ".html", ".htm", ".css", ".scss", ".sass", ".less",
        ".csv", ".tsv", ".parquet", ".feather",
        # Notebooks
        ".ipynb",
        # Other text
        ".log", ".ini", ".properties", ".env", ".example",
    })

    # Binary extensions to skip (but extract text from some)
    SKIP_EXTS: Set[str] = field(default_factory=lambda: {
        ".exe", ".dll", ".so", ".dylib", ".bin", ".dat", ".db", ".sqlite",
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".webp", ".ico",
        ".mp3", ".mp4", ".avi", ".mkv", ".mov", ".wav", ".flac",
        ".zip", ".tar", ".gz", ".rar", ".7z", ".xz", ".bz2",
        ".pdf",  # handled specially
        ".docx", ".doc", ".odt",  # handled specially
        ".pptx", ".ppt", ".xlsx", ".xls",
        ".woff", ".woff2", ".ttf", ".eot",
        ".pyc", ".pyo", ".pyd", ".class", ".jar", ".war",
    })

    # Chunking config
    CHUNK_SIZE: int = 512  # tokens
    CHUNK_OVERLAP: int = 50  # tokens
    MIN_CHUNK_SIZE: int = 50  # tokens

    # Embedding model - Ollama-served (space-efficient, no local torch)
    EMBEDDING_MODEL: str = "mxbai-embed-large:latest"
    EMBEDDING_DIM: int = 1024
    EMBEDDING_BATCH_SIZE: int = 16
    OLLAMA_BASE_URL: str = "http://100.77.185.123:11434"

    # Database paths
    BASE_DIR: Path = Path(r"C:\Users\user\local_indexer")
    FTS_DB_PATH: Path = BASE_DIR / "indexer" / "fts_index.db"
    VECTOR_DB_PATH: Path = BASE_DIR / "indexer" / "vector_db"
    VAULT_PATH: Path = BASE_DIR / "vault" / "KnowledgeVault"
    CHUNKS_PATH: Path = BASE_DIR / "indexer" / "chunks.jsonl"
    METADATA_PATH: Path = BASE_DIR / "indexer" / "metadata.jsonl"

    # API config
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8765

    # File size limits
    MAX_FILE_SIZE_MB: int = 100  # Skip files larger than this
    MAX_TEXT_EXTRACT_MB: int = 10  # Max text to extract from single file

    # Parallel processing
    WORKER_COUNT: int = 1

config = Config()