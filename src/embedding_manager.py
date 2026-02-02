from typing import List
import os
import numpy as np
import logging
import torch

# 🔒 Force transformers / HF Hub into offline mode
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"

logger = logging.getLogger(__name__)

# Try to import SentenceTransformer - make it optional
try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError as e:
    logger.warning(f"[EmbeddingManager] sentence_transformers not available: {e}")
    SentenceTransformer = None
    SENTENCE_TRANSFORMERS_AVAILABLE = False
except Exception as e:
    logger.error(f"[EmbeddingManager] Failed to import SentenceTransformer: {e}")
    SentenceTransformer = None
    SENTENCE_TRANSFORMERS_AVAILABLE = False


class EmbeddingManager:
    """Manages document embeddings using sentence transformers."""

    def __init__(self, model_name: str = "models/e5-large-v2", device: str = "cpu"):
        # Prefer GPU if available and requested
        self.device = "cuda" if (device == "cuda" and torch.cuda.is_available()) else "cpu"
        self.model_name = model_name

        logger.info(f"Loading embedding model: {model_name} on {self.device}")

        if not SENTENCE_TRANSFORMERS_AVAILABLE:
            logger.error("[EmbeddingManager] SentenceTransformer not available - embeddings will be disabled")
            self.model = None
            return

        # Resolve model path relative to project root if needed
        local_model_path = model_name
        if not os.path.isabs(local_model_path):
            base_dir = os.path.dirname(os.path.dirname(__file__))  # project root
            local_model_path = os.path.join(base_dir, local_model_path)

        if not os.path.exists(local_model_path):
            # 🔴 No online fallback anymore — fail fast with clear message
            raise FileNotFoundError(
                f"Local embedding model not found at: {local_model_path}\n"
                f"Please download 'e5-large-v2' and place it there "
                f"(or update Config.EMBEDDING_MODEL to the correct local path)."
            )

        # 🔒 Hard offline: use only local files
        self.model = SentenceTransformer(
            local_model_path,
            device=self.device,
            local_files_only=True,  # ⬅ key flag
        )
        print("[OK] Loaded local E5-Large-V2 model from:", local_model_path)

        logger.info(f"[OK] Embedding model loaded successfully on {self.device}")

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts."""
        if self.model is None:
            raise RuntimeError("Embedding model not available")
        try:
            embeddings = self.model.encode(
                texts,
                batch_size=8,  # Reduced for CPU performance
                show_progress_bar=len(texts) > 100,
                convert_to_numpy=True,
            )
            return embeddings.tolist()
        except Exception as e:
            logger.error(f"Error generating embeddings: {e}")
            raise

    def embed_query(self, query: str) -> List[float]:
        """Generate embedding for a single query."""
        if self.model is None:
            raise RuntimeError("Embedding model not available")
        try:
            embedding = self.model.encode([query], convert_to_numpy=True)
            return embedding[0].tolist()
        except Exception as e:
            logger.error(f"Error generating query embedding: {e}")
            raise

    def get_embedding_dimension(self) -> int:
        """Get the dimension of the embeddings."""
        return self.model.get_sentence_embedding_dimension()
