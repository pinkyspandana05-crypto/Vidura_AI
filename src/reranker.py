# src/reranker.py - OFFLINE-SAFE VERSION WITH LOGGING

import logging
import os
from typing import List, Tuple

logger = logging.getLogger(__name__)

# 🔒 Force transformers / HF Hub into offline mode (same as in EmbeddingManager)
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"

# Try to import CrossEncoder - make it optional
try:
    from sentence_transformers import CrossEncoder
    CROSS_ENCODER_AVAILABLE = True
except ImportError as e:
    logger.warning(f"[Reranker] sentence_transformers not available: {e}")
    CrossEncoder = None
    CROSS_ENCODER_AVAILABLE = False
except Exception as e:
    logger.error(f"[Reranker] Failed to import CrossEncoder: {e}")
    CrossEncoder = None
    CROSS_ENCODER_AVAILABLE = False


class Reranker:
    """
    Reranker implementation using a CrossEncoder model for precision scoring.
    Loads model strictly from local files / cache (no online fallback).
    """

    def __init__(self, model_name: str):
        self.model = None
        logger.info(f"[Reranker] Attempting to load CrossEncoder model: {model_name}")

        if not CROSS_ENCODER_AVAILABLE:
            logger.error("[Reranker] CrossEncoder not available - reranker will be disabled")
            return

        try:
            # Hard-offline: use local_files_only=True so it never tries internet
            self.model = CrossEncoder(
                model_name,
                local_files_only=True,  # ⬅ key flag
            )
            logger.info(f"[OK] [Reranker] Successfully loaded model: {model_name}")

        except Exception as e:
            # This catches failure to load local model (missing cache / wrong path)
            logger.error(
                f"[ERROR] [Reranker] Failed to load model '{model_name}' in offline mode. "
                f"Ensure the model is downloaded locally or the path is correct. Error: {e}"
            )
            self.model = None

        if self.model is None:
            # Fallback for when the model fails to load
            logger.warning("[Reranker] Model loading failed. Reranker will be non-functional.")

    def rerank(self, query: str, passages: List[str]) -> List[Tuple[int, float]]:
        if self.model is None:
            # Return candidates with a default low score if model failed to load
            logger.warning(
                "[Reranker] Reranker model is not initialized. Returning fallback scores."
            )
            # Dummy results: keep original order, low confidence
            return [(i, 0.01) for i in range(len(passages))]

        # Create query-passage pairs
        pairs = [(query, passage) for passage in passages]

        # Get raw scores (batch process for speed)
        batch_size = min(32, len(pairs))  # Larger batches for better throughput
        scores = []
        for i in range(0, len(pairs), batch_size):
            batch_pairs = pairs[i:i+batch_size]
            batch_scores = self.model.predict(batch_pairs)
            scores.extend(batch_scores)

        # Combine original index with new score and sort
        indexed_scores = list(enumerate(scores))
        # Sort by score in descending order
        reranked_results = sorted(indexed_scores, key=lambda x: x[1], reverse=True)

        return reranked_results
