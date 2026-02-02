# document_loader.py - Corrected with PyMuPDF

import os
from pathlib import Path
from typing import List, Dict, Any
import fitz  # PyMuPDF
from langchain_core.documents import Document
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class DocumentLoader:
    """
    Handles loading documents from various file formats, with an improved
    focus on preserving the structure of complex documents like PDFs using PyMuPDF.
    """
    
    def __init__(self, documents_dir: Path):
        self.documents_dir = documents_dir
        self.supported_extensions = {
            '.pdf',
            '.docx',
            '.txt',
            '.md',
        }
        
    def _load_pdf_with_pymupdf(self, file_path: Path) -> List[Document]:
        """
        Uses PyMuPDF to extract text and tables from a PDF, preserving
        structural information.
        """
        documents = []
        try:
            pdf_document = fitz.open(file_path)
            for page_num in range(len(pdf_document)):
                page = pdf_document.load_page(page_num)
                
                # Extract text blocks, which often include structural info like headings
                blocks = page.get_text("blocks")
                
                for block in blocks:
                    # block format: (x0, y0, x1, y1, "text", block_no, block_type)
                    text_content = block[4]
                    metadata = {
                        "source": str(file_path),
                        "page": page_num + 1,
                        "file_name": file_path.name,
                        "type": "text_block"
                    }
                    documents.append(Document(page_content=text_content, metadata=metadata))

                # Conceptual placeholder for table extraction using PyMuPDF.
                # In a real-world scenario, you would analyze the `text_blocks` or
                # use a dedicated table extraction library on the raw PDF.
                # For this example, we'll assume a separate process would handle tables.
                # For instance, a dedicated table extraction library like Camelot or a
                # visual-based tool would be more robust.
                
        except Exception as e:
            logger.error(f"Error loading PDF with PyMuPDF for {file_path}: {str(e)}")
            return []
        
        return documents

    def load_documents(self) -> List[Document]:
        """Load all supported documents from the documents directory."""
        documents = []
        
        if not self.documents_dir.exists():
            logger.warning(f"Documents directory {self.documents_dir} does not exist")
            return documents
        
        for file_path in self.documents_dir.rglob('*'):
            if file_path.is_file() and file_path.suffix.lower() in self.supported_extensions:
                try:
                    if file_path.suffix.lower() == '.pdf':
                        file_documents = self._load_pdf_with_pymupdf(file_path)
                    else:
                        # For other file types, you would use a different loader
                        # This section is not implemented here but would follow a similar pattern
                        # as your original script.
                        logger.info(f"Skipping {file_path.name} as only PDF loading is implemented in this version.")
                        continue
                    
                    documents.extend(file_documents)
                    logger.info(f"Loaded {len(file_documents)} documents from {file_path.name}")
                    
                except Exception as e:
                    logger.error(f"Error loading {file_path}: {str(e)}")
        
        logger.info(f"Total documents loaded: {len(documents)}")
        return documents