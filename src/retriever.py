# src/retriever.py - BEAST MODE
from typing import List, Optional, Tuple
from langchain_core.documents import Document
from src.vector_store import VectorStore
from src.embedding_manager import EmbeddingManager
from config import Config
import logging

logger = logging.getLogger(__name__)

# Attempt to import Reranker and KeywordRetriever (for conceptual components)
# NOTE: Ensure you have created src/reranker.py and installed 'sentence-transformers'
try:
    from src.reranker import Reranker
except ImportError:
    Reranker = None
    logger.warning(
        "Reranker class not found. The 'reranked' strategy will fall back to semantic search."
    )

# try:
#     from src.keyword_retriever import KeywordRetriever
# except ImportError:
#     KeywordRetriever = None
#     logger.warning("KeywordRetriever class not found. The 'hybrid' strategy will fall back to semantic search.")


class Retriever:
    """Advanced RAG retriever combining Semantic, Hybrid, and Reranking strategies."""

    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        logger.info("Initializing BEAST MODE Retriever...")
        self.config = Config()

        # 1. Core Components
        self.embedding_manager = EmbeddingManager(
            model_name=self.config.EMBEDDING_MODEL,
            device=self.config.EMBEDDING_DEVICE,
        )

        self.vector_store = VectorStore(
            db_path=self.config.VECTOR_DB_DIR,
            collection_name=self.config.COLLECTION_NAME,
            embedding_manager=self.embedding_manager,
        )

        # 2. Advanced Components (Initialize the instances)
        if Reranker:
            self.reranker = Reranker(model_name=self.config.RERANKER_MODEL)
        else:
            # Ensure attribute exists even if import failed
            self.reranker = None

        # self.keyword_retriever = KeywordRetriever(vector_store_ref=self.vector_store) if KeywordRetriever else None
        self.keyword_retriever = None  # Keeping this conceptual for now

        # 3. Retrieval Parameters
        # For consistent factual answers, keep final top_k low (3–4).
        configured_top_k = getattr(self.config, "TOP_K_RETRIEVAL", 3) or 3
        if configured_top_k > 4:
            logger.info(
                f"Configured TOP_K_RETRIEVAL={configured_top_k} is high for consistent QA. "
                "Clamping to 4."
            )
            configured_top_k = 4
        self.top_k = max(1, configured_top_k)

        # Fetch more candidates for reranking (3–4x final_k) so reranker has room.
        configured_rerank_k = getattr(
            self.config, "RERANK_K_CANDIDATES", self.top_k * 4
        ) or (self.top_k * 4)
        if configured_rerank_k < self.top_k:
            configured_rerank_k = self.top_k * 4
        self.rerank_k = configured_rerank_k

        self.lambda_mult = 0.9  # Default for MMR balance

        self._initialized = True
        logger.info(
            f"BEAST MODE Retriever initialized successfully with top_k={self.top_k}, "
            f"rerank_k={self.rerank_k}."
        )

    def _get_where_clause(self, filter_by: Optional[str]) -> Optional[dict]:
        """Helper to construct the vector store filter."""
        if filter_by:
            return {"file_name": {"$eq": filter_by}}
        return None

    def get_relevant_chunks(
        self,
        query: str,
        top_k: Optional[int] = None,
        filter_by: Optional[str] = None,
        strategy: str = "reranked",  # Default to the most powerful strategy
    ) -> List[Document]:
        """
        Main retrieval method using the selected strategy.
        """
        # Use caller-provided top_k if given, otherwise the consistent default.
        k = top_k if top_k is not None else self.top_k
        if k <= 0:
            logger.warning(
                f"Requested top_k={k} is non-positive. Falling back to top_k={self.top_k}."
            )
            k = self.top_k

        where = self._get_where_clause(filter_by)

        if self.vector_store.get_collection_count() == 0:
            logger.warning("Vector store is empty.")
            return []

        try:
            if strategy == "reranked":
                # Note: This method only returns documents, not scores.
                documents = self._get_chunks_reranked(query, k, where)
            elif strategy == "hybrid":
                documents = self._get_chunks_hybrid(query, k, where)
            elif strategy == "mmr":
                documents = self._get_chunks_mmr(query, k, where, self.lambda_mult)
            else:  # Defaults to basic semantic
                documents_with_scores = self.vector_store.similarity_search(
                    query, k, where=where
                )
                documents = [doc for doc, score in documents_with_scores]

            logger.info(f"Retrieved {len(documents)} chunks using '{strategy}' strategy.")
            return documents

        except Exception as e:
            logger.error(f"Error during advanced chunk retrieval: {e}")
            return []

    # --------------------------------------------------------------------------
    # 1. Reranking (Highest Impact)
    # --------------------------------------------------------------------------
    def _get_chunks_reranked(
        self, query: str, final_k: int, where: Optional[dict]
    ) -> List[Document]:
        """Fetch candidates, then use a cross-encoder model for re-ranking."""

        candidate_k = max(final_k, self.rerank_k)
        candidates_with_scores = self.vector_store.similarity_search(
            query, candidate_k, where=where
        )

        if not candidates_with_scores:
            logger.warning("No candidates found for reranking.")
            return []

        candidate_documents = [doc for doc, score in candidates_with_scores]

        if not self.reranker:
            logger.warning("Reranker not initialized. Falling back to semantic top-k.")
            return candidate_documents[:final_k]

        # --- Reranking Logic ---
        passages = [doc.page_content for doc in candidate_documents]
        reranked_results = self.reranker.rerank(query, passages)
        # Reranked results contain (document_index, new_score)

        # Select the new top-k based on reranker score
        sorted_indices = [idx for idx, score in reranked_results][:final_k]
        final_documents = [candidate_documents[i] for i in sorted_indices]

        logger.info(
            f"Reranked {len(candidate_documents)} candidates and returned top {final_k}."
        )
        return final_documents

    # --------------------------------------------------------------------------
    # 2. Hybrid Search (Conceptual)
    # --------------------------------------------------------------------------
    def _get_chunks_hybrid(
        self, query: str, k: int, where: Optional[dict]
    ) -> List[Document]:
        """Combines semantic and keyword search using Reciprocal Rank Fusion (RRF)."""
        # Placeholder: Fall back to semantic
        semantic_results_with_scores = self.vector_store.similarity_search(
            query, k, where=where
        )
        logger.warning("Hybrid Search is conceptual. Falling back to semantic top-k.")
        return [doc for doc, score in semantic_results_with_scores[:k]]

    # --------------------------------------------------------------------------
    # 3. Maximum Marginal Relevance (MMR) (Conceptual)
    # --------------------------------------------------------------------------
    def _get_chunks_mmr(
        self, query: str, k: int, where: Optional[dict], lambda_mult: float
    ) -> List[Document]:
        """Retrieves documents balancing relevance to query and diversity from each other."""
        # Placeholder: Fall back to semantic
        documents_with_scores = self.vector_store.similarity_search(
            query, k, where=where
        )
        logger.warning("MMR Search is conceptual. Falling back to semantic top-k.")
        return [doc for doc, score in documents_with_scores[:k]]

    # --------------------------------------------------------------------------
    # Utility & Score Methods (FIXES for routes.py)
    # --------------------------------------------------------------------------
    def get_stats(self) -> dict:
        """
        Returns statistics about the indexed documents, required by routes.py
        for the document count check.
        """
        try:
            count = self.vector_store.get_collection_count()
            return {"total_documents": count, "status": "Ready"}
        except Exception as e:
            logger.error(f"Error getting vector store stats: {e}")
            return {"total_documents": 0, "status": "Error"}

    def get_relevant_chunks_with_scores(
        self, query: str, top_k: Optional[int] = None, filter_by: Optional[str] = None
    ) -> List[Tuple[Document, float]]:
        """
        FIXED: Retrieves chunks along with their RERANKER relevance scores,
        required by routes.py for the confidence check.
        """
        k = top_k if top_k is not None else self.top_k
        if k <= 0:
            logger.warning(
                f"Requested top_k={k} is non-positive. Falling back to top_k={self.top_k}."
            )
            k = self.top_k

        where = self._get_where_clause(filter_by)

        if self.vector_store.get_collection_count() == 0:
            return []

        # 1. Fetch a larger pool of candidates (using the rerank_k setting)
        candidate_k = max(k, self.rerank_k)
        candidates_with_scores = self.vector_store.similarity_search(
            query, candidate_k, where=where
        )

        if not candidates_with_scores:
            logger.warning("No candidates found for score check.")
            return []

        candidate_documents = [doc for doc, score in candidates_with_scores]

        # 2. Check if reranker is available and should be used for scoring
        if self.reranker:
            passages = [doc.page_content for doc in candidate_documents]
            # rerank returns a list of (index, score) tuples, sorted by score.
            reranked_results = self.reranker.rerank(query, passages)

            # Build the final list using reranker scores for the top results
            final_list: List[Tuple[Document, float]] = []
            # Iterate through the top k reranked results
            for i in range(min(k, len(reranked_results))):
                index, reranker_score = reranked_results[i]
                document = candidate_documents[index]
                final_list.append((document, reranker_score))

            if final_list:
                logger.info(
                    f"Using Reranker score for confidence check. "
                    f"Max score: {final_list[0][1]:.3f}"
                )
            return final_list

        else:
            # Fallback to semantic search score if reranker is not available
            logger.warning(
                "Reranker not available. Using semantic search score for confidence check."
            )
            return candidates_with_scores[:k]
