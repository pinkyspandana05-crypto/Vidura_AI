# document_loader.py - Corrected with PyMuPDF

import os
from pathlib import Path
from typing import List, Dict, Any
import fitz  # PyMuPDF
from langchain_core.documents import Document
import logging

# Try to import docx2txt for .docx support
try:
    import docx2txt
    DOCX_SUPPORT = True
except ImportError:
    DOCX_SUPPORT = False
    logger.warning("docx2txt not available. DOCX files will be skipped.")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DocumentLoader:
    """
    Handles loading documents from various file formats, with an improved
    focus on preserving the structure of complex documents like PDFs using PyMuPDF.
    Now: one combined Document per PDF (instead of hundreds of tiny blocks),
    so downstream chunking works properly.
    """

    def __init__(self, documents_dir: Path):
        self.documents_dir = documents_dir
        self.supported_extensions = {
            ".pdf",
            ".docx",
            ".txt",
            ".md",
        }

    def _load_pdf_with_pymupdf(self, file_path: Path) -> List[Document]:
        """
        Uses PyMuPDF to extract text from a PDF.

        IMPORTANT CHANGE:
        - Previously: returned MANY small Documents (one per text block).
        - Now: returns ONE combined Document per PDF file, with all pages merged.
        """
        try:
            pdf_document = fitz.open(file_path)
        except Exception as e:
            logger.error(f"Error opening PDF with PyMuPDF for {file_path}: {str(e)}")
            return []

        all_page_texts: List[str] = []

        try:
            for page_num in range(len(pdf_document)):
                page = pdf_document.load_page(page_num)

                # Extract text blocks
                blocks = page.get_text("blocks")
                block_texts: List[str] = []

                for block in blocks:
                    # block format: (x0, y0, x1, y1, "text", block_no, block_type)
                    text_content = (block[4] or "").strip()
                    if text_content:
                        block_texts.append(text_content)

                if block_texts:
                    # Join blocks for this page
                    page_text = "\n".join(block_texts).strip()
                    if page_text:
                        # Optional: mark page boundaries in the combined text
                        page_header = f"\n\n=== Page {page_num + 1} ===\n"
                        all_page_texts.append(page_header + page_text)

        except Exception as e:
            logger.error(f"Error reading pages from {file_path}: {str(e)}")
            return []
        finally:
            pdf_document.close()

        if not all_page_texts:
            logger.warning(f"No text found in PDF: {file_path}")
            return []

        combined_text = "\n".join(all_page_texts).strip()
        if not combined_text:
            return []

        metadata: Dict[str, Any] = {
            "source": str(file_path),
            "file_name": file_path.name,
            "type": "pdf_document",
            "page_count": len(all_page_texts),
        }

        combined_doc = Document(page_content=combined_text, metadata=metadata)
        return [combined_doc]

    def _load_docx_with_docx2txt(self, file_path: Path) -> List[Document]:
        """
        Uses docx2txt to extract text from a DOCX file.
        """
        if not DOCX_SUPPORT:
            logger.warning(f"DOCX support not available. Skipping {file_path}")
            return []

        try:
            text = docx2txt.process(str(file_path))
            if not text or not text.strip():
                logger.warning(f"No text found in DOCX: {file_path}")
                return []

            metadata: Dict[str, Any] = {
                "source": str(file_path),
                "file_name": file_path.name,
                "type": "docx_document",
                "page_count": 1,  # DOCX doesn't have pages like PDF
            }

            doc = Document(page_content=text.strip(), metadata=metadata)
            return [doc]

        except Exception as e:
            logger.error(f"Error loading DOCX {file_path}: {str(e)}")
            return []

    def load_documents(self) -> List[Document]:
        """Load all supported documents from the documents directory."""
        documents: List[Document] = []

        if not self.documents_dir.exists():
            logger.warning(f"Documents directory {self.documents_dir} does not exist")
            return documents

        for file_path in self.documents_dir.rglob("*"):
            if file_path.is_file() and file_path.suffix.lower() in self.supported_extensions:
                try:
                    if file_path.suffix.lower() == ".pdf":
                        file_documents = self._load_pdf_with_pymupdf(file_path)
                    elif file_path.suffix.lower() == ".docx":
                        file_documents = self._load_docx_with_docx2txt(file_path)
                    else:
                        # For other file types, you would use a different loader
                        logger.info(
                            f"Skipping {file_path.name} as only PDF and DOCX loading is implemented."
                        )
                        continue

                    documents.extend(file_documents)
                    logger.info(
                        f"Loaded {len(file_documents)} document(s) from {file_path.name}"
                    )

                except Exception as e:
                    logger.error(f"Error loading {file_path}: {str(e)}")

        logger.info(f"Total documents loaded: {len(documents)}")
        return documents
