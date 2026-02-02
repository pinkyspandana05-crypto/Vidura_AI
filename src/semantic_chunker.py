import logging
import re
from typing import List, Dict, Any

import nltk
from pathlib import Path
from langchain_core.documents import Document

from src.embedding_manager import EmbeddingManager

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# --- Use LOCAL NLTK data only (offline safe) ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
NLTK_LOCAL_PATH = PROJECT_ROOT / "nltk_data"

# Add local nltk_data folder to search path
nltk.data.path.append(str(NLTK_LOCAL_PATH))

# Check availability
try:
    nltk.data.find("tokenizers/punkt")
    logger.info("[OK] NLTK 'punkt' found in local nltk_data folder")
except LookupError:
    logger.warning("[WARN] NLTK 'punkt' not found locally. PDF text splitting may fail offline.")



class SemanticChunker:
    """
    Semantic-aware text chunker that:
    - Respects chunk_size & chunk_overlap (character-based)
    - Handles text, tables, and images
    - Produces chunks around ~chunk_size characters (good for RAG)
    """

    def __init__(
        self,
        embedding_manager: EmbeddingManager,
        chunk_size: int = 2000,
        chunk_overlap: int = 400,
        similarity_threshold: float = 0.70,
    ):
        self.embedding_manager = embedding_manager
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.similarity_threshold = similarity_threshold

    # -----------------------------
    # Basic text utilities
    # -----------------------------

    def _preprocess_text(self, text: str) -> str:
        """Clean up whitespace and line breaks."""
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _get_sentences(self, text: str) -> List[str]:
        """Robust sentence splitter."""
        try:
            sentences = nltk.sent_tokenize(text)
            return [s.strip() for s in sentences if s.strip()]
        except Exception:
            # Simple fallback if NLTK fails
            return [s.strip() for s in text.split(". ") if s.strip()]

    # -----------------------------
    # Core: build size-controlled chunks
    # -----------------------------

    def _build_chunks(self, sentences: List[str]) -> List[str]:
        """
        Build chunks up to CHUNK_SIZE, adding CHUNK_OVERLAP characters between chunks.
        This is the heart of getting ~900–1100 char chunks instead of tiny ones.
        """
        chunks: List[str] = []
        current = ""

        for sent in sentences:
            if not current:
                current = sent
                continue

            # If adding this sentence keeps us within target size → append
            if len(current) + len(sent) + 1 <= self.chunk_size:
                current += " " + sent
            else:
                # Finalize current chunk
                chunks.append(current)

                # Create overlap (tail of previous chunk)
                if self.chunk_overlap > 0:
                    overlap = current[-self.chunk_overlap :]
                    current = overlap + " " + sent
                else:
                    current = sent

        if current.strip():
            chunks.append(current.strip())

        return chunks

    def _semantic_split(self, text: str) -> List[str]:
        """
        Main text splitting pipeline.
        No KMeans, no tiny clusters – just stable, size-controlled chunks.
        """
        text = self._preprocess_text(text)

        # Very short text → no split
        if len(text) <= self.chunk_size:
            return [text]

        sentences = self._get_sentences(text)
        if not sentences:
            return [text]

        # Build chunks around target size
        chunks = self._build_chunks(sentences)

        # Safety: if any chunk is abnormally large, slice it hard
        final_chunks: List[str] = []
        for c in chunks:
            if len(c) > self.chunk_size * 2:
                # Hard slice if really oversized
                for i in range(0, len(c), self.chunk_size):
                    final_chunks.append(c[i : i + self.chunk_size])
            else:
                final_chunks.append(c)

        return final_chunks

    # -----------------------------
    # Special handlers for tables/images
    # -----------------------------

    def _handle_table(self, doc: Document) -> List[Document]:
        """Create a single descriptive chunk for a table."""
        table_text = doc.page_content or ""
        cleaned_text = self._preprocess_text(table_text)

        chunk_content = f"Table from document:\n\n{cleaned_text}"
        new_doc = Document(
            page_content=chunk_content,
            metadata={
                **doc.metadata,
                "chunk_id": 0,
                "chunk_method": "table_handler",
                "total_chunks": 1,
            },
        )
        return [new_doc]

    def _handle_image(self, doc: Document) -> List[Document]:
        """Create a single chunk for an image description."""
        image_text = (doc.page_content or "").strip()

        if image_text:
            cleaned_text = self._preprocess_text(image_text)
            chunk_content = f"Image from document with description:\n\n{cleaned_text}"
        else:
            chunk_content = "Image from document (no text description available)."

        new_doc = Document(
            page_content=chunk_content,
            metadata={
                **doc.metadata,
                "chunk_id": 0,
                "chunk_method": "image_handler",
                "total_chunks": 1,
            },
        )
        return [new_doc]

    # -----------------------------
    # Public API
    # -----------------------------

    def chunk_documents(self, documents: List[Document]) -> List[Document]:
        """
        Apply chunking based on content type:
        - 'table'  → single descriptive chunk
        - 'image'  → single description chunk
        - 'text'/'title'/'header' → semantic size-controlled chunks
        - unknown → treat as plain text
        """
        chunked_docs: List[Document] = []

        for doc in documents:
            content_type = doc.metadata.get("category", "text")
            text = doc.page_content or ""

            try:
                if content_type == "table":
                    chunked_docs.extend(self._handle_table(doc))

                elif content_type == "image":
                    chunked_docs.extend(self._handle_image(doc))

                else:
                    # Default: treat as text (includes 'text', 'title', 'header', unknown)
                    chunks = self._semantic_split(text)

                    for i, chunk_content in enumerate(chunks):
                        if not chunk_content.strip():
                            continue

                        position_ratio = (
                            i / max(1, len(chunks) - 1) if len(chunks) > 1 else 0.0
                        )

                        chunk_doc = Document(
                            page_content=chunk_content,
                            metadata={
                                **doc.metadata,
                                "chunk_id": i,
                                "chunk_method": "semantic_final",
                                "total_chunks": len(chunks),
                                "chunk_position": position_ratio,
                                "chunk_size": len(chunk_content),
                                "original_doc_size": len(text),
                            },
                        )
                        chunked_docs.append(chunk_doc)

            except Exception as e:
                logger.error(
                    f"Error chunking document {doc.metadata.get('file_name', 'unknown')}: {e}"
                )

        logger.info(
            f"Created {len(chunked_docs)} chunks from {len(documents)} elements"
        )

        # Log chunking method statistics
        method_stats: Dict[str, int] = {}
        for d in chunked_docs:
            method = d.metadata.get("chunk_method", "unknown")
            method_stats[method] = method_stats.get(method, 0) + 1

        logger.info(f"Chunking methods used: {method_stats}")

        return chunked_docs
