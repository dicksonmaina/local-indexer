import subprocess
import json
import re
from pathlib import Path
from typing import Optional, Dict, Any
import logging

logger = logging.getLogger(__name__)

class TextExtractor:
    def __init__(self, config):
        self.config = config
        self._check_tools()

    def _check_tools(self):
        self.has_pandoc = self._cmd_exists("pandoc")
        self.has_pdftotext = self._cmd_exists("pdftotext")
        self.has_tesseract = self._cmd_exists("tesseract")
        self.has_ripgrep = self._cmd_exists("rg")

    def _cmd_exists(self, cmd: str) -> bool:
        try:
            subprocess.run([cmd, "--version"], capture_output=True, check=False)
            return True
        except FileNotFoundError:
            return False

    def extract(self, file_path: Path) -> Optional[str]:
        """Extract text from any file."""
        ext = file_path.suffix.lower()

        try:
            if ext == ".pdf":
                return self._extract_pdf(file_path)
            elif ext in {".docx", ".doc", ".odt", ".rtf"}:
                return self._extract_office(file_path)
            elif ext in {".xlsx", ".xls", ".csv", ".tsv"}:
                return self._extract_spreadsheet(file_path)
            elif ext in {".pptx", ".ppt"}:
                return self._extract_presentation(file_path)
            elif ext == ".ipynb":
                return self._extract_notebook(file_path)
            elif ext in {".jpg", ".jpeg", ".png", ".tiff", ".bmp", ".webp"}:
                return self._extract_image_ocr(file_path)
            elif ext in self.config.DOCUMENT_EXTS:
                return self._extract_text(file_path)
            else:
                return self._extract_text(file_path)
        except Exception as e:
            logger.warning(f"Extraction failed for {file_path}: {e}")
            return None

    def _extract_text(self, file_path: Path) -> Optional[str]:
        """Extract text from plain text files."""
        try:
            encodings = ['utf-8', 'latin-1', 'cp1252', 'utf-16']
            for enc in encodings:
                try:
                    text = file_path.read_text(encoding=enc)
                    return self._clean_text(text)
                except UnicodeDecodeError:
                    continue
            return None
        except Exception as e:
            logger.warning(f"Text read failed for {file_path}: {e}")
            return None

    def _extract_pdf(self, file_path: Path) -> Optional[str]:
        """Extract text from PDF using pdftotext or pandoc."""
        if self.has_pdftotext:
            try:
                result = subprocess.run(
                    ["pdftotext", "-layout", str(file_path), "-"],
                    capture_output=True, text=True, timeout=60
                )
                if result.returncode == 0 and result.stdout.strip():
                    return self._clean_text(result.stdout)
            except Exception as e:
                logger.warning(f"pdftotext failed for {file_path}: {e}")

        if self.has_pandoc:
            try:
                result = subprocess.run(
                    ["pandoc", str(file_path), "-t", "plain"],
                    capture_output=True, text=True, timeout=60
                )
                if result.returncode == 0 and result.stdout.strip():
                    return self._clean_text(result.stdout)
            except Exception as e:
                logger.warning(f"pandoc PDF failed for {file_path}: {e}")

        return None

    def _extract_office(self, file_path: Path) -> Optional[str]:
        """Extract text from Office documents using pandoc."""
        if not self.has_pandoc:
            return None
        try:
            result = subprocess.run(
                ["pandoc", str(file_path), "-t", "plain"],
                capture_output=True, text=True, timeout=60
            )
            if result.returncode == 0 and result.stdout.strip():
                return self._clean_text(result.stdout)
        except Exception as e:
            logger.warning(f"Office extraction failed for {file_path}: {e}")
        return None

    def _extract_spreadsheet(self, file_path: Path) -> Optional[str]:
        """Extract text from spreadsheets."""
        ext = file_path.suffix.lower()
        if ext in {".csv", ".tsv"}:
            return self._extract_text(file_path)
        if self.has_pandoc:
            try:
                result = subprocess.run(
                    ["pandoc", str(file_path), "-t", "plain"],
                    capture_output=True, text=True, timeout=60
                )
                if result.returncode == 0 and result.stdout.strip():
                    return self._clean_text(result.stdout)
            except Exception as e:
                logger.warning(f"Spreadsheet extraction failed for {file_path}: {e}")
        return None

    def _extract_presentation(self, file_path: Path) -> Optional[str]:
        """Extract text from presentations."""
        if self.has_pandoc:
            try:
                result = subprocess.run(
                    ["pandoc", str(file_path), "-t", "plain"],
                    capture_output=True, text=True, timeout=60
                )
                if result.returncode == 0 and result.stdout.strip():
                    return self._clean_text(result.stdout)
            except Exception as e:
                logger.warning(f"Presentation extraction failed for {file_path}: {e}")
        return None

    def _extract_notebook(self, file_path: Path) -> Optional[str]:
        """Extract text from Jupyter notebooks."""
        try:
            data = json.loads(file_path.read_text(encoding='utf-8'))
            cells = []
            for cell in data.get("cells", []):
                if cell.get("cell_type") in ("markdown", "code"):
                    source = cell.get("source", [])
                    if isinstance(source, list):
                        source = "".join(source)
                    cells.append(source)
            return self._clean_text("\n\n".join(cells))
        except Exception as e:
            logger.warning(f"Notebook extraction failed for {file_path}: {e}")
        return None

    def _extract_image_ocr(self, file_path: Path) -> Optional[str]:
        """Extract text from images using Tesseract OCR."""
        if not self.has_tesseract:
            return None
        try:
            result = subprocess.run(
                ["tesseract", str(file_path), "-", "-l", "eng"],
                capture_output=True, text=True, timeout=30
            )
            if result.returncode == 0 and result.stdout.strip():
                return self._clean_text(result.stdout)
        except Exception as e:
            logger.warning(f"OCR failed for {file_path}: {e}")
        return None

    def _clean_text(self, text: str) -> str:
        """Clean extracted text."""
        text = re.sub(r'\r\n?', '\n', text)
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = re.sub(r'[ \t]{2,}', ' ', text)
        text = text.strip()
        return text[:self.config.MAX_TEXT_EXTRACT_MB * 1024 * 1024]

    def extract_with_metadata(self, file_path: Path) -> Dict[str, Any]:
        """Extract text and return with metadata."""
        text = self.extract(file_path)
        stat = file_path.stat()
        return {
            "path": str(file_path),
            "name": file_path.name,
            "ext": file_path.suffix.lower(),
            "size": stat.st_size,
            "mtime": stat.st_mtime,
            "text": text,
            "text_length": len(text) if text else 0,
        }