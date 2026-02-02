import os
from pathlib import Path
from typing import Final # <--- Assuming you added this!

class Config:
    # Project paths
    PROJECT_ROOT = Path(__file__).parent
    DOCUMENTS_DIR = PROJECT_ROOT / "documents"
    VECTOR_DB_DIR = PROJECT_ROOT / "data" / "vector_db"
    MODELS_DIR = PROJECT_ROOT / "models"
    STATIC_DIR = PROJECT_ROOT / "static"
    
    # Embedding model configuration
    EMBEDDING_MODEL = "models/e5-large-v2"#weight and good performance
    EMBEDDING_DEVICE = "cpu"  # Change to "cuda" if you have GPU
    
    # Semantic chunking configuration
    CHUNK_SIZE = 1000  # Back to 1000 for better context continuity
    CHUNK_OVERLAP = 200  # Back to 200 for better overlap
    SIMILARITY_THRESHOLD = 0.7  # For semantic chunking
    
    # Vector store configuration
    VECTOR_STORE_TYPE = "chroma"
    COLLECTION_NAME = "documents"
    
    # Retrieval configuration
    # TOP_K_RETRIEVAL = 5  <--- REMOVE THIS DUPLICATE LINE
    
    # FastAPI configuration
    HOST = "127.0.0.1"
    PORT = 8800
    RELOAD = True
    
    # --- RAG RETRIEVER ENHANCEMENT CONFIG ---
    # NOTE: The configuration below now controls TOP_K_RETRIEVAL
    
    # Number of candidates to retrieve from the vector store BEFORE reranking (high recall)
    RERANK_K_CANDIDATES: Final[int] = 40  # Balanced for speed and coverage

    # Final number of documents to return AFTER reranking/MMR (high precision/diversity)
    TOP_K_RETRIEVAL: Final[int] = 10  # Increased for comprehensive coverage

    # Name of the Reranker model (e.g., a cross-encoder model)
    RERANKER_MODEL: Final[str] = "BAAI/bge-reranker-base"
        
    # Ensure directories exist
    DOCUMENTS_DIR.mkdir(exist_ok=True)
    VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(exist_ok=True)
    STATIC_DIR.mkdir(exist_ok=True)